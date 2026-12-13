import {
  Alert,
  Badge,
  Button,
  Card,
  Grid,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useState } from "react";
import {
  METRIC_LABELS,
  useEvaluation,
  useEvaluations,
  useJudgmentInfo,
  useRunEvaluation,
} from "../api/evaluations";
import { useProfiles, type Strategy } from "../api/search";

const STATUS_COLORS: Record<string, string> = {
  running: "blue",
  completed: "green",
  failed: "red",
};

function fmt(value: number | undefined): string {
  return value === undefined ? "-" : value.toFixed(3);
}

function MetricTiles({ metrics }: { metrics: Record<string, number> }) {
  const entries = Object.entries(metrics).filter(
    ([key]) => METRIC_LABELS[key] !== undefined,
  );
  if (entries.length === 0) return null;
  return (
    <SimpleGrid cols={{ base: 2, sm: 4, lg: 7 }} mt="sm">
      {entries.map(([key, value]) => (
        <Card key={key} withBorder padding="sm" radius="md">
          <Text size="xs" c="dimmed">
            {METRIC_LABELS[key]}
          </Text>
          <Text fw={700} size="lg">
            {value.toFixed(3)}
          </Text>
        </Card>
      ))}
    </SimpleGrid>
  );
}

export default function Evaluations() {
  const [strategy, setStrategy] = useState<Strategy>("hybrid");
  const [profile, setProfile] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [limit, setLimit] = useState<number>(10);
  const [k, setK] = useState<number>(10);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const { data: judgmentInfo } = useJudgmentInfo("techdocs-v1");
  const { data: profileData } = useProfiles();
  const anyRunning =
    useEvaluations(true).data?.evaluations.some((e) => e.status === "running") ??
    false;
  const { data: evalData, isLoading } = useEvaluations(anyRunning);
  const { data: detail } = useEvaluation(selectedId);
  const runMutation = useRunEvaluation();

  const profiles = (profileData?.profiles ?? []).filter((p) =>
    p.strategies.includes(strategy),
  );
  // Keep the profile selection valid for the chosen strategy (defaults to
  // the strategy's first profile — the backend default).
  const effectiveProfile =
    profile && profiles.some((p) => p.name === profile)
      ? profile
      : (profiles[0]?.name ?? null);

  const run = () => {
    runMutation.mutate(
      {
        strategy,
        ranking_profile: effectiveProfile,
        name: name.trim() || null,
        limit,
        k,
        dataset_version: "techdocs-v1",
      },
      { onSuccess: () => setName("") },
    );
  };

  return (
    <>
      <Title order={2}>Evaluations</Title>

      <Card withBorder padding="md" mt="md">
        <Group justify="space-between">
          <Group>
            <Text fw={500}>Judgment set</Text>
            <Badge variant="light" color="grape">
              {judgmentInfo?.queries ?? "…"} queries
            </Badge>
            <Badge variant="light" color="grape">
              {judgmentInfo?.judgments ?? "…"} graded judgments
            </Badge>
            <Text size="sm" c="dimmed">
              source: {judgmentInfo?.judgment_source ?? "…"} · dataset{" "}
              {judgmentInfo?.dataset_version ?? "…"}
            </Text>
          </Group>
        </Group>
        <Text size="xs" c="dimmed" mt="xs">
          Documents without a judgment are never treated as irrelevant —
          pool sparsity is reported via judged coverage (SRS FR-07).
        </Text>
      </Card>

      <Card withBorder padding="md" mt="md">
        <Title order={4}>Run an evaluation</Title>
        <Grid mt="sm" align="end">
          <Grid.Col span={{ base: 12, md: 4 }}>
            <SegmentedControl
              fullWidth
              data={[
                { value: "lexical", label: "Lexical" },
                { value: "vector", label: "Vector" },
                { value: "hybrid", label: "Hybrid" },
              ]}
              value={strategy}
              onChange={(value) => setStrategy(value as Strategy)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 3 }}>
            <TextInput
              label="Run name (optional)"
              placeholder="e.g. hybrid-baseline"
              value={name}
              onChange={(event) => setName(event.currentTarget.value)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 6, md: 2 }}>
            <NumberInput
              label="Result limit"
              min={1}
              max={100}
              value={limit}
              onChange={(value) => setLimit(Number(value) || 10)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 6, md: 2 }}>
            <NumberInput
              label="K (metrics@K)"
              min={1}
              max={100}
              value={k}
              onChange={(value) => setK(Number(value) || 10)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 3 }}>
            <Select
              label="Ranking profile"
              data={profiles.map((p) => ({
                value: p.name,
                label: p.name,
              }))}
              value={effectiveProfile}
              onChange={setProfile}
              allowDeselect={false}
            />
          </Grid.Col>
        </Grid>
        {k > limit && (
          <Alert color="red" mt="sm">
            K must not exceed the result limit (P@K divides by K).
          </Alert>
        )}
        <Group mt="md">
          <Button
            onClick={run}
            loading={runMutation.isPending}
            disabled={k > limit}
          >
            Run evaluation
          </Button>
          {runMutation.data && (
            <Text size="sm" c="green">
              Scheduled run {runMutation.data.evaluation_id.slice(0, 8)} — it
              executes in the background; the list refreshes automatically.
            </Text>
          )}
          {runMutation.isError && (
            <Text size="sm" c="red">
              {(runMutation.error as Error).message}
            </Text>
          )}
        </Group>
      </Card>

      <Card withBorder padding="md" mt="md">
        <Title order={4}>Runs</Title>
        {isLoading ? (
          <Skeleton height={80} mt="sm" />
        ) : (
          <Table mt="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th>
                <Table.Th>Strategy / profile</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>NDCG@K</Table.Th>
                <Table.Th>P@K</Table.Th>
                <Table.Th>MRR</Table.Th>
                <Table.Th>Coverage</Table.Th>
                <Table.Th>Queries</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(evalData?.evaluations ?? []).map((evaluation) => (
                <Table.Tr
                  key={evaluation.id}
                  onClick={() => setSelectedId(evaluation.id)}
                  style={{
                    cursor: "pointer",
                    fontWeight:
                      selectedId === evaluation.id ? 600 : undefined,
                  }}
                >
                  <Table.Td>{evaluation.name ?? evaluation.id.slice(0, 8)}</Table.Td>
                  <Table.Td>
                    {evaluation.retrieval_strategy} / {evaluation.ranking_profile}
                  </Table.Td>
                  <Table.Td>
                    <Badge
                      color={STATUS_COLORS[evaluation.status] ?? "gray"}
                      variant="light"
                    >
                      {evaluation.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{fmt(evaluation.metrics.ndcg_at_k)}</Table.Td>
                  <Table.Td>{fmt(evaluation.metrics.precision_at_k)}</Table.Td>
                  <Table.Td>{fmt(evaluation.metrics.reciprocal_rank)}</Table.Td>
                  <Table.Td>
                    {fmt(evaluation.metrics.judged_coverage_at_k)}
                  </Table.Td>
                  <Table.Td>{evaluation.query_count}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {(evalData?.evaluations.length ?? 0) === 0 && !isLoading && (
          <Text c="dimmed" mt="sm">
            No evaluation runs yet.
          </Text>
        )}
      </Card>

      {detail && (
        <Card withBorder padding="md" mt="md">
          <Group justify="space-between">
            <Title order={4}>
              {detail.name ?? detail.id.slice(0, 8)} — per-query breakdown
            </Title>
            <Text size="sm" c="dimmed">
              {detail.retrieval_strategy} / {detail.ranking_profile} · limit{" "}
              {detail.result_limit} · K {detail.k} · dataset{" "}
              {detail.dataset_version}
            </Text>
          </Group>
          {detail.error && (
            <Alert color="red" mt="sm">
              Run failed: {detail.error}
            </Alert>
          )}
          <MetricTiles metrics={detail.metrics} />
          <Table mt="md" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Query</Table.Th>
                <Table.Th>P@K</Table.Th>
                <Table.Th>R@K</Table.Th>
                <Table.Th>MRR</Table.Th>
                <Table.Th>NDCG@K</Table.Th>
                <Table.Th>MAP@K</Table.Th>
                <Table.Th>Coverage</Table.Th>
                <Table.Th>Latency (ms)</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {detail.results.map((result) => (
                <Table.Tr key={result.query_id}>
                  <Table.Td>
                    <Text size="sm">{result.query_text}</Text>
                  </Table.Td>
                  <Table.Td>{result.precision_at_k.toFixed(3)}</Table.Td>
                  <Table.Td>{result.recall_at_k.toFixed(3)}</Table.Td>
                  <Table.Td>{result.reciprocal_rank.toFixed(3)}</Table.Td>
                  <Table.Td>{result.ndcg_at_k.toFixed(3)}</Table.Td>
                  <Table.Td>{result.map_at_k.toFixed(3)}</Table.Td>
                  <Table.Td>{result.judged_coverage.toFixed(3)}</Table.Td>
                  <Table.Td>{result.latency_ms.toFixed(0)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Card>
      )}
    </>
  );
}
