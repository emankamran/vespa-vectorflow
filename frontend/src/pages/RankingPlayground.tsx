/** Ranking Playground (SRS FR-05): tune fusion parameters, preview live
 * results, A/B two configurations, save a configuration as an experiment.
 *
 * All parameters are QUERY-TIME Vespa inputs — the deployed application
 * package and its default rank profiles are never modified by playground
 * changes. */

import { useMutation } from "@tanstack/react-query";
import {
  Alert,
  Badge,
  Button,
  Card,
  Divider,
  Grid,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  Slider,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useMemo, useState } from "react";
import {
  useCreateExperiment,
  type ExperimentCreateRequest,
} from "../api/experiments";
import type { ProfileInfo, SearchResponse, Strategy } from "../api/search";
import { runSearch, useProfiles } from "../api/search";
import { ResultCard } from "../components/ResultCard";

const DEFAULT_PROFILE: Record<Strategy, string> = {
  lexical: "bm25_only",
  vector: "vector_only",
  hybrid: "hybrid_weighted",
};

interface ConfigState {
  strategy: Strategy;
  profile: string;
  parameters: Record<string, number>;
}

/** Parameter sliders generated from the profile's parameter metadata. */
function ParameterSliders({
  profile,
  values,
  onChange,
  labelPrefix,
}: {
  profile: ProfileInfo | undefined;
  values: Record<string, number>;
  onChange: (name: string, value: number) => void;
  labelPrefix?: string;
}) {
  if (!profile || profile.parameters.length === 0) {
    return (
      <Text size="sm" c="dimmed">
        This profile has no tunable parameters.
      </Text>
    );
  }
  return (
    <Stack gap="xs">
      {profile.parameters.map((param) => (
        <div key={param.name}>
          <Text size="sm">
            {labelPrefix ? `${labelPrefix} ` : ""}
            {param.name}
          </Text>
          <Slider
            label={(value) => value.toFixed(2)}
            min={param.minimum}
            max={param.maximum}
            step={(param.maximum - param.minimum) / 100}
            value={values[param.name] ?? param.default}
            onChange={(value) => onChange(param.name, value)}
            marks={[
              { value: param.minimum, label: String(param.minimum) },
              { value: param.default, label: "default" },
              { value: param.maximum, label: String(param.maximum) },
            ]}
          />
          <Text size="xs" c="dimmed">
            {param.description}
          </Text>
        </div>
      ))}
    </Stack>
  );
}

export default function RankingPlayground() {
  const [query, setQuery] = useState("");
  const [configA, setConfigA] = useState<ConfigState>({
    strategy: "hybrid",
    profile: DEFAULT_PROFILE.hybrid,
    parameters: {},
  });
  const [configB, setConfigB] = useState<ConfigState>({
    strategy: "hybrid",
    profile: "hybrid_reranked",
    parameters: {},
  });
  const [experimentName, setExperimentName] = useState("");

  const profilesQuery = useProfiles();
  const profiles = profilesQuery.data?.profiles ?? [];
  const profileInfos = useMemo(
    () => new Map(profiles.map((p) => [p.name, p])),
    [profiles],
  );

  const previewA = useMutation({
    mutationFn: () =>
      runSearch({
        query,
        strategy: configA.strategy,
        ranking_profile: configA.profile as never,
        parameters: configA.parameters,
        limit: 5,
      }),
  });
  const previewB = useMutation({
    mutationFn: () =>
      runSearch({
        query,
        strategy: configB.strategy,
        ranking_profile: configB.profile as never,
        parameters: configB.parameters,
        limit: 5,
      }),
  });

  const runBoth = () => {
    if (!query.trim()) return;
    previewA.mutate();
    previewB.mutate();
  };

  const createExperiment = useCreateExperiment();
  const saveAsExperiment = () => {
    if (!query.trim() && !experimentName.trim()) return;
    const request: ExperimentCreateRequest = {
      name: experimentName.trim(),
      strategy: configA.strategy,
      ranking_profile: configA.profile as never,
      parameters: configA.parameters,
      limit: 10,
      k: 10,
      dataset_version: "techdocs-v1",
    };
    createExperiment.mutate(request, { onSuccess: () => setExperimentName("") });
  };

  const strategiesFor = (profileName: string): Strategy[] =>
    profileInfos.get(profileName)?.strategies ?? [];

  const resultColumn = (
    title: string,
    response: SearchResponse | undefined,
    pending: boolean,
    error: Error | null,
  ) => (
    <Card withBorder padding="md" radius="md">
      <Group justify="space-between">
        <Title order={5}>{title}</Title>
        {response && (
          <Badge variant="light" color="blue">
            {response.latency_ms.toFixed(1)} ms
          </Badge>
        )}
      </Group>
      {error && (
        <Alert color="red" mt="sm">
          {error.message}
        </Alert>
      )}
      {pending && <Text c="dimmed" mt="sm">Searching…</Text>}
      {response && (
        <Stack gap="sm" mt="sm">
          {response.results.length === 0 && (
            <Text c="dimmed">No results.</Text>
          )}
          {response.results.map((result) => (
            <ResultCard key={result.id} result={result} />
          ))}
        </Stack>
      )}
    </Card>
  );

  return (
    <>
      <Title order={2}>Ranking Playground</Title>
      <Text c="dimmed" mt="xs">
        Fusion parameters are passed as query-time Vespa inputs — the deployed
        rank profiles are never modified (SRS FR-05).
      </Text>

      <Card withBorder padding="md" mt="md">
        <Group grow align="flex-end">
          <TextInput
            label="Test query"
            placeholder="e.g. liveness and readiness probes"
            value={query}
            onChange={(event) => setQuery(event.currentTarget.value)}
          />
          <Button onClick={runBoth} loading={previewA.isPending || previewB.isPending}>
            Preview both configurations
          </Button>
        </Group>
      </Card>

      <Grid mt="md">
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card withBorder padding="md" radius="md">
            <Title order={5}>Configuration A</Title>
            <SegmentedControl
              fullWidth
              mt="sm"
              data={[
                { value: "lexical", label: "Lexical" },
                { value: "vector", label: "Vector" },
                { value: "hybrid", label: "Hybrid" },
              ]}
              value={configA.strategy}
              onChange={(value) => {
                const strategy = value as Strategy;
                const allowed = profiles.filter((p) =>
                  p.strategies.includes(strategy),
                );
                setConfigA({
                  strategy,
                  profile: allowed[0]?.name ?? DEFAULT_PROFILE[strategy],
                  parameters: {},
                });
              }}
            />
            <Select
              label="Ranking profile"
              mt="sm"
              data={profiles
                .filter((p) => p.strategies.includes(configA.strategy))
                .map((p) => p.name)}
              value={configA.profile}
              allowDeselect={false}
              onChange={(value) =>
                setConfigA((prev) => ({
                  ...prev,
                  profile: value ?? prev.profile,
                  parameters: {},
                }))
              }
            />
            <Divider my="sm" />
            <ParameterSliders
              profile={profileInfos.get(configA.profile)}
              values={configA.parameters}
              onChange={(name, value) =>
                setConfigA((prev) => ({
                  ...prev,
                  parameters: { ...prev.parameters, [name]: value },
                }))
              }
            />
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card withBorder padding="md" radius="md">
            <Title order={5}>Configuration B</Title>
            <SegmentedControl
              fullWidth
              mt="sm"
              data={[
                { value: "lexical", label: "Lexical" },
                { value: "vector", label: "Vector" },
                { value: "hybrid", label: "Hybrid" },
              ]}
              value={configB.strategy}
              onChange={(value) => {
                const strategy = value as Strategy;
                const allowed = profiles.filter((p) =>
                  p.strategies.includes(strategy),
                );
                setConfigB({
                  strategy,
                  profile: allowed[0]?.name ?? DEFAULT_PROFILE[strategy],
                  parameters: {},
                });
              }}
            />
            <Select
              label="Ranking profile"
              mt="sm"
              data={profiles
                .filter((p) => p.strategies.includes(configB.strategy))
                .map((p) => p.name)}
              value={configB.profile}
              allowDeselect={false}
              onChange={(value) =>
                setConfigB((prev) => ({
                  ...prev,
                  profile: value ?? prev.profile,
                  parameters: {},
                }))
              }
            />
            <Divider my="sm" />
            <ParameterSliders
              profile={profileInfos.get(configB.profile)}
              values={configB.parameters}
              onChange={(name, value) =>
                setConfigB((prev) => ({
                  ...prev,
                  parameters: { ...prev.parameters, [name]: value },
                }))
              }
            />
          </Card>
        </Grid.Col>
      </Grid>

      <Grid mt="md">
        <Grid.Col span={{ base: 12, lg: 6 }}>
          {resultColumn(
            `A: ${configA.profile}`,
            previewA.data,
            previewA.isPending,
            previewA.error,
          )}
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 6 }}>
          {resultColumn(
            `B: ${configB.profile}`,
            previewB.data,
            previewB.isPending,
            previewB.error,
          )}
        </Grid.Col>
      </Grid>

      <Card withBorder padding="md" mt="md">
        <Title order={5}>Save configuration A as an experiment</Title>
        <Text size="sm" c="dimmed" mt="xs">
          The saved configuration can then be evaluated against the judgment
          set on the Experiments page.
        </Text>
        <Group mt="sm" grow align="flex-end">
          <TextInput
            label="Experiment name"
            placeholder="e.g. lexical-heavy-fusion"
            value={experimentName}
            onChange={(event) => setExperimentName(event.currentTarget.value)}
          />
          <Button
            onClick={saveAsExperiment}
            loading={createExperiment.isPending}
            disabled={
              !experimentName.trim() || strategiesFor(configA.profile).length === 0
            }
          >
            Save as experiment
          </Button>
        </Group>
        {createExperiment.error && (
          <Alert color="red" mt="sm">
            {(createExperiment.error as Error).message}
          </Alert>
        )}
      </Card>
    </>
  );
}
