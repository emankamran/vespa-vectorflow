/** Search Explorer (SRS FR-06): search form, result cards, strategy compare. */

import { useMutation } from "@tanstack/react-query";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useMemo, useState } from "react";
import type {
  CompareResponse,
  ProfileInfo,
  SearchResponse,
  Strategy,
} from "../api/search";
import { runCompare, runSearch, useProfiles } from "../api/search";
import { ResultCard } from "../components/ResultCard";

const DEFAULT_PROFILE: Record<Strategy, string> = {
  lexical: "bm25_only",
  vector: "vector_only",
  hybrid: "hybrid_weighted",
};

function latencyLine(response: SearchResponse): string {
  return [
    `total ${response.latency_ms.toFixed(1)} ms`,
    `embedding ${response.embedding_latency_ms.toFixed(1)} ms`,
    `vespa ${response.vespa_query_latency_ms.toFixed(1)} ms`,
  ].join(" | ");
}

export default function SearchExplorer() {
  const [query, setQuery] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("hybrid");
  const [profileName, setProfileName] = useState<string>(
    DEFAULT_PROFILE.hybrid,
  );
  const [limit, setLimit] = useState<number>(10);
  const [category, setCategory] = useState("");
  const [docType, setDocType] = useState("");
  const [parameters, setParameters] = useState<Record<string, number>>({});
  const [compareMode, setCompareMode] = useState(false);

  const profilesQuery = useProfiles();
  const profiles = profilesQuery.data?.profiles ?? [];

  const allowedProfiles = useMemo(
    () => profiles.filter((p) => p.strategies.includes(strategy)),
    [profiles, strategy],
  );

  const currentProfile: ProfileInfo | undefined = useMemo(
    () => profiles.find((p) => p.name === profileName),
    [profiles, profileName],
  );

  // Keep the selected profile compatible with the strategy.
  if (allowedProfiles.length > 0 && !allowedProfiles.some((p) => p.name === profileName)) {
    setProfileName(allowedProfiles[0].name);
  }

  const searchMutation = useMutation({ mutationFn: runSearch });
  const compareMutation = useMutation({ mutationFn: runCompare });

  const execute = () => {
    if (!query.trim()) return;
    const filters: Record<string, string> = {};
    if (category.trim()) filters.category = category.trim();
    if (docType.trim()) filters.doc_type = docType.trim();
    const requestParameters = Object.fromEntries(
      currentProfile?.parameters
        .map((p) => [p.name, parameters[p.name] ?? p.default])
        .filter(([, v]) => v !== undefined) ?? [],
    );
    if (compareMode) {
      compareMutation.mutate({
        query: query.trim(),
        limit,
        filters,
        parameters: requestParameters,
      });
    } else {
      searchMutation.mutate({
        query: query.trim(),
        strategy,
        ranking_profile: profileName as never,
        limit,
        filters,
        parameters: requestParameters,
      });
    }
  };

  const response = searchMutation.data;
  const compare = compareMutation.data;
  const error = searchMutation.error ?? compareMutation.error;

  return (
    <Stack gap="md">
      <Title order={2}>Search Explorer</Title>

      <Card withBorder padding="md">
        <Stack gap="sm">
          <Group grow gap="sm">
            <TextInput
              placeholder="Search the indexed documents..."
              value={query}
              onChange={(e) => setQuery(e.currentTarget.value)}
              onKeyDown={(e) => e.key === "Enter" && execute()}
              data-testid="search-input"
            />
            <Button onClick={execute} loading={searchMutation.isPending || compareMutation.isPending}>
              Search
            </Button>
          </Group>

          <Group grow gap="sm" wrap="wrap">
            <SegmentedControl
              data={[
                { value: "lexical", label: "Lexical (BM25)" },
                { value: "vector", label: "Vector" },
                { value: "hybrid", label: "Hybrid" },
              ]}
              value={strategy}
              onChange={(value) => setStrategy(value as Strategy)}
            />
            <Select
              label="Ranking profile"
              data={allowedProfiles.map((p) => ({
                value: p.name,
                label: p.name,
              }))}
              value={profileName}
              onChange={(value) => setProfileName(value ?? profileName)}
              disabled={compareMode || allowedProfiles.length === 0}
            />
            <NumberInput
              label="Results"
              value={limit}
              onChange={(value) => setLimit(Number(value) || 10)}
              min={1}
              max={100}
            />
          </Group>

          <Group gap="sm" wrap="wrap">
            <TextInput
              placeholder="Filter: category"
              value={category}
              onChange={(e) => setCategory(e.currentTarget.value)}
              size="sm"
            />
            <TextInput
              placeholder="Filter: doc type"
              value={docType}
              onChange={(e) => setDocType(e.currentTarget.value)}
              size="sm"
            />
            <Checkbox
              label="Compare all strategies"
              checked={compareMode}
              onChange={(e) => setCompareMode(e.currentTarget.checked)}
            />
          </Group>

          {!compareMode && currentProfile && currentProfile.parameters.length > 0 && (
            <>
              <Divider label="Ranking parameters" labelPosition="left" />
              <Group gap="sm" wrap="wrap">
                {currentProfile.parameters.map((param) => (
                  <NumberInput
                    key={param.name}
                    label={param.name}
                    description={param.description}
                    value={parameters[param.name] ?? param.default}
                    min={param.minimum}
                    max={param.maximum}
                    step={0.05}
                    onChange={(value) =>
                      setParameters((prev) => ({
                        ...prev,
                        [param.name]: Number(value),
                      }))
                    }
                    w={180}
                  />
                ))}
              </Group>
            </>
          )}
        </Stack>
      </Card>

      {error && (
        <Alert color="red" title="Search failed">
          {(error as Error).message}
        </Alert>
      )}

      {compareMode && compare && (
        <CompareView compare={compare} />
      )}

      {!compareMode && response && (
        <Stack gap="sm">
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {response.total_results} results | profile{" "}
              <b>{response.ranking_profile}</b>
            </Text>
            <Text size="sm" c="dimmed" ff="monospace">
              {latencyLine(response)}
            </Text>
          </Group>
          {response.results.length === 0 && (
            <Alert color="yellow">No documents matched the query.</Alert>
          )}
          {response.results.map((result) => (
            <ResultCard key={result.id} result={result} />
          ))}
        </Stack>
      )}
    </Stack>
  );
}

function CompareView({ compare }: { compare: CompareResponse }) {
  const strategyOrder = ["lexical", "vector", "hybrid"] as const;
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">
          Same query, three strategies, limit {compare.limit} (FR-05.7)
        </Text>
        <Text size="sm" c="dimmed" ff="monospace">
          embedding {compare.embedding_latency_ms.toFixed(1)} ms | total{" "}
          {compare.total_latency_ms.toFixed(1)} ms
        </Text>
      </Group>

      <SimpleGrid cols={{ base: 1, md: 3 }}>
        {strategyOrder.map((strategy) => {
          const results = compare.strategies[strategy];
          return (
            <Stack key={strategy} gap="xs">
              <Group justify="space-between">
                <Text fw={600}>{strategy}</Text>
                <Badge variant="light" color="gray">
                  {results?.total_results ?? 0} hits
                </Badge>
              </Group>
              <Text size="xs" c="dimmed" ff="monospace">
                {results ? `${results.latency_ms.toFixed(1)} ms | ${results.ranking_profile}` : ""}
              </Text>
              {(results?.results ?? []).map((result, index) => (
                <Card key={result.id} withBorder padding="xs">
                  <Group justify="space-between" wrap="nowrap">
                    <Text size="sm" truncate>
                      #{index + 1} {result.title}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {result.score.toFixed(3)}
                    </Text>
                  </Group>
                </Card>
              ))}
            </Stack>
          );
        })}
      </SimpleGrid>

      <Divider label="Overlap analysis" labelPosition="left" />
      <Table striped highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Document</Table.Th>
            <Table.Th>Strategies</Table.Th>
            <Table.Th>Positions</Table.Th>
            <Table.Th>Unique to</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {compare.overlap.map((entry) => (
            <Table.Tr key={entry.document_id}>
              <Table.Td>{entry.title || entry.document_id.slice(0, 12)}</Table.Td>
              <Table.Td>
                <Group gap={4}>
                  {entry.strategies.map((s) => (
                    <Badge key={s} size="sm" variant="light">
                      {s}
                    </Badge>
                  ))}
                </Group>
              </Table.Td>
              <Table.Td>
                <Group gap={4}>
                  {Object.entries(entry.positions).map(([s, pos]) => (
                    <Badge key={s} size="sm" variant="outline" color="gray">
                      {s}: #{pos}
                    </Badge>
                  ))}
                </Group>
              </Table.Td>
              <Table.Td>{entry.unique_to ?? ""}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  );
}
