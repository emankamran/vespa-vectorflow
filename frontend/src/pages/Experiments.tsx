/** Experiments (SRS FR-06): saved configurations, evaluation runs, and
 * experiment-vs-baseline metric comparison — all numbers come from real
 * evaluation runs over the judgment set. */

import {
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Select,
  SimpleGrid,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useState } from "react";
import {
  useCreateExperiment,
  useEvaluateExperiment,
  useExperiments,
  type ExperimentSummary,
} from "../api/experiments";
import { METRIC_LABELS } from "../api/evaluations";
import { useProfiles, type Strategy } from "../api/search";

const METRIC_KEYS = [
  "ndcg_at_k",
  "precision_at_k",
  "recall_at_k",
  "reciprocal_rank",
] as const;

function bestEvaluation(experiment: ExperimentSummary) {
  const completed = experiment.evaluations.filter(
    (evaluation) => evaluation.status === "completed",
  );
  if (completed.length === 0) return null;
  return completed.reduce((best, current) =>
    (current.metrics.ndcg_at_k ?? 0) > (best.metrics.ndcg_at_k ?? 0)
      ? current
      : best,
  );
}

function ComparisonCard({
  experiment,
  baseline,
}: {
  experiment: ExperimentSummary;
  baseline: ExperimentSummary | null;
}) {
  const experimentBest = bestEvaluation(experiment);
  const baselineBest = baseline ? bestEvaluation(baseline) : null;
  if (!experimentBest || !baselineBest) return null;
  const deltaNdcg =
    experimentBest.metrics.ndcg_at_k - baselineBest.metrics.ndcg_at_k;
  return (
    <Card withBorder padding="md" radius="md" mt="sm">
      <Group justify="space-between">
        <Text fw={500}>
          vs baseline “{baseline!.name}” (best completed runs)
        </Text>
        <Badge variant="light" color={deltaNdcg >= 0 ? "green" : "red"}>
          Δ NDCG@K {deltaNdcg >= 0 ? "+" : ""}
          {deltaNdcg.toFixed(3)}
        </Badge>
      </Group>
      <SimpleGrid cols={{ base: 2, sm: 4 }} mt="sm">
        {METRIC_KEYS.map((key) => {
          const experimentValue = experimentBest.metrics[key] ?? 0;
          const baselineValue = baselineBest!.metrics[key] ?? 0;
          const delta = experimentValue - baselineValue;
          return (
            <Card key={key} withBorder padding="sm" radius="md">
              <Text size="xs" c="dimmed">
                {METRIC_LABELS[key]}
              </Text>
              <Text fw={700}>{experimentValue.toFixed(3)}</Text>
              <Text size="xs" c={delta >= 0 ? "green" : "red"}>
                baseline {baselineValue.toFixed(3)} ({delta >= 0 ? "+" : ""}
                {delta.toFixed(3)})
              </Text>
            </Card>
          );
        })}
      </SimpleGrid>
    </Card>
  );
}

export default function Experiments() {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("hybrid");
  const [baselineId, setBaselineId] = useState<string | null>(null);

  const anyRunning =
    useExperiments(true).data?.experiments.some(
      (experiment) =>
        experiment.status === "running" ||
        experiment.evaluations.some((e) => e.status === "running"),
    ) ?? false;
  const { data, isLoading } = useExperiments(anyRunning);
  const experiments = data?.experiments ?? [];

  const { data: profileData } = useProfiles();
  const profiles = profileData?.profiles ?? [];
  const defaultProfile = profiles.find((p) =>
    p.strategies.includes(strategy),
  );

  const createExperiment = useCreateExperiment();
  const evaluateExperiment = useEvaluateExperiment();

  const create = () => {
    if (!name.trim()) return;
    createExperiment.mutate(
      {
        name: name.trim(),
        description: description.trim() || null,
        strategy,
        ranking_profile: defaultProfile?.name ?? null,
        dataset_version: "techdocs-v1",
        limit: 10,
        k: 10,
      },
      {
        onSuccess: () => {
          setName("");
          setDescription("");
        },
      },
    );
  };

  const baseline =
    experiments.find((experiment) => experiment.id === baselineId) ?? null;

  return (
    <>
      <Title order={2}>Experiments</Title>

      <Card withBorder padding="md" mt="md">
        <Title order={4}>New experiment</Title>
        <Group grow mt="sm" align="flex-end">
          <TextInput
            label="Name"
            placeholder="e.g. lexical-heavy-fusion"
            value={name}
            onChange={(event) => setName(event.currentTarget.value)}
          />
          <TextInput
            label="Description (optional)"
            value={description}
            onChange={(event) => setDescription(event.currentTarget.value)}
          />
          <Select
            label="Strategy"
            data={[
              { value: "lexical", label: "Lexical" },
              { value: "vector", label: "Vector" },
              { value: "hybrid", label: "Hybrid" },
            ]}
            value={strategy}
            allowDeselect={false}
            onChange={(value) => setStrategy(value as Strategy)}
          />
          <Button
            onClick={create}
            loading={createExperiment.isPending}
            disabled={!name.trim()}
          >
            Save configuration
          </Button>
        </Group>
        {createExperiment.error && (
          <Alert color="red" mt="sm">
            {(createExperiment.error as Error).message}
          </Alert>
        )}
        <Text size="xs" c="dimmed" mt="sm">
          Tuned parameters are set in the Ranking Playground (“Save as
          experiment”). Here you can register configurations with the
          profiles' default parameters, then evaluate them.
        </Text>
      </Card>

      <Card withBorder padding="md" mt="md">
        <Group justify="space-between">
          <Title order={4}>Saved experiments</Title>
          <Select
            placeholder="Compare against baseline…"
            data={experiments.map((experiment) => ({
              value: experiment.id,
              label: experiment.name,
            }))}
            value={baselineId}
            onChange={setBaselineId}
            clearable
            w={300}
          />
        </Group>
        {isLoading && <Text c="dimmed" mt="sm">Loading…</Text>}
        {!isLoading && experiments.length === 0 && (
          <Text c="dimmed" mt="sm">
            No experiments saved yet — create one above or save a playground
            configuration.
          </Text>
        )}
        {experiments.map((experiment) => {
          const best = bestEvaluation(experiment);
          return (
            <Card key={experiment.id} withBorder padding="md" radius="md" mt="sm">
              <Group justify="space-between">
                <div>
                  <Text fw={600}>{experiment.name}</Text>
                  <Text size="sm" c="dimmed">
                    {experiment.retrieval_strategy} /{" "}
                    {experiment.ranking_profile}
                    {Object.keys(experiment.parameters).length > 0 && (
                      <>
                        {" "}
                        ·{" "}
                        {Object.entries(experiment.parameters)
                          .map(([key, value]) => `${key}=${value}`)
                          .join(" ")}
                      </>
                    )}
                  </Text>
                  {experiment.description && (
                    <Text size="sm" c="dimmed">
                      {experiment.description}
                    </Text>
                  )}
                </div>
                <Group>
                  {best ? (
                    <Badge variant="light" color="green">
                      best NDCG@{experiment.k}{" "}
                      {(best.metrics.ndcg_at_k ?? 0).toFixed(3)}
                    </Badge>
                  ) : (
                    <Badge variant="light" color="gray">
                      not evaluated yet
                    </Badge>
                  )}
                  <Button
                    size="xs"
                    variant="light"
                    loading={evaluateExperiment.isPending}
                    onClick={() => evaluateExperiment.mutate(experiment.id)}
                  >
                    Evaluate
                  </Button>
                </Group>
              </Group>
              {experiment.evaluations.length > 0 && (
                <Table mt="sm" highlightOnHover>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Run</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>NDCG@K</Table.Th>
                      <Table.Th>P@K</Table.Th>
                      <Table.Th>MRR</Table.Th>
                      <Table.Th>Coverage</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {experiment.evaluations.map((evaluation) => (
                      <Table.Tr key={evaluation.id}>
                        <Table.Td>
                          {evaluation.name ?? evaluation.id.slice(0, 8)}
                        </Table.Td>
                        <Table.Td>{evaluation.status}</Table.Td>
                        <Table.Td>
                          {(evaluation.metrics.ndcg_at_k ?? 0).toFixed(3)}
                        </Table.Td>
                        <Table.Td>
                          {(evaluation.metrics.precision_at_k ?? 0).toFixed(3)}
                        </Table.Td>
                        <Table.Td>
                          {(evaluation.metrics.reciprocal_rank ?? 0).toFixed(3)}
                        </Table.Td>
                        <Table.Td>
                          {(
                            evaluation.metrics.judged_coverage_at_k ?? 0
                          ).toFixed(3)}
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
              {baseline && baseline.id !== experiment.id && (
                <ComparisonCard experiment={experiment} baseline={baseline} />
              )}
              {evaluateExperiment.error && (
                <Alert color="red" mt="sm">
                  {(evaluateExperiment.error as Error).message}
                </Alert>
              )}
            </Card>
          );
        })}
      </Card>
    </>
  );
}
