/** Performance Lab (SRS FR-08): latency benchmark runs — warmup-then-measure,
 * honest percentiles, concurrency sweeps. All numbers are real measured
 * end-to-end timings; nothing is estimated. */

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
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useState } from "react";
import {
  useBenchmarks,
  useRunBenchmark,
  type BenchmarkSummary,
} from "../api/benchmarks";
import type { Strategy } from "../api/search";

const STATUS_COLORS: Record<string, string> = {
  running: "blue",
  completed: "green",
  failed: "red",
};

function StatsTiles({ benchmark }: { benchmark: BenchmarkSummary }) {
  const stats = benchmark.stats;
  const tiles: Array<[string, string]> = [
    ["p50", stats.p50_ms !== undefined ? `${stats.p50_ms} ms` : "–"],
    ["p95", stats.p95_ms !== undefined ? `${stats.p95_ms} ms` : "–"],
    ["p99", stats.p99_ms !== undefined ? `${stats.p99_ms} ms` : "–"],
    ["mean", stats.mean_ms !== undefined ? `${stats.mean_ms} ms` : "–"],
    ["min / max", `${stats.min_ms ?? "–"} / ${stats.max_ms ?? "–"} ms`],
    [
      "throughput",
      stats.throughput_qps !== undefined ? `${stats.throughput_qps} qps` : "–",
    ],
  ];
  return (
    <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }} mt="sm">
      {tiles.map(([label, value]) => (
        <Card key={label} withBorder padding="sm" radius="md">
          <Text size="xs" c="dimmed">
            {label}
          </Text>
          <Text fw={700}>{value}</Text>
        </Card>
      ))}
    </SimpleGrid>
  );
}

export default function PerformanceLab() {
  const [strategy, setStrategy] = useState<Strategy>("hybrid");
  const [queryCount, setQueryCount] = useState<number>(20);
  const [concurrency, setConcurrency] = useState<number>(1);
  const [warmupCount, setWarmupCount] = useState<number>(5);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const anyRunning =
    useBenchmarks(true).data?.benchmarks.some((b) => b.status === "running") ??
    false;
  const { data, isLoading } = useBenchmarks(anyRunning);
  const benchmarks = data?.benchmarks ?? [];
  const runBenchmark = useRunBenchmark();

  const run = () => {
    runBenchmark.mutate({
      strategy,
      query_count: queryCount,
      concurrency,
      warmup_count: warmupCount,
      limit: 10,
      dataset_version: "techdocs-v1",
    });
  };

  return (
    <>
      <Title order={2}>Performance Lab</Title>
      <Text c="dimmed" mt="xs">
        Each sample is a full end-to-end search round trip (embedding when the
        strategy needs it + Vespa query). Warmup queries run first and are
        excluded from the distribution — cold start is a separate number.
      </Text>

      <Card withBorder padding="md" mt="md">
        <Title order={4}>Run a benchmark</Title>
        <Grid mt="sm" align="end">
          <Grid.Col span={{ base: 12, md: 3 }}>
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
          <Grid.Col span={{ base: 4, md: 2 }}>
            <NumberInput
              label="Measured queries"
              min={1}
              max={200}
              value={queryCount}
              onChange={(value) => setQueryCount(Number(value) || 20)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 4, md: 2 }}>
            <NumberInput
              label="Concurrency"
              min={1}
              max={16}
              value={concurrency}
              onChange={(value) => setConcurrency(Number(value) || 1)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 4, md: 2 }}>
            <NumberInput
              label="Warmup queries"
              min={0}
              max={50}
              value={warmupCount}
              onChange={(value) => setWarmupCount(Number(value) || 0)}
            />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 3 }}>
            <Button onClick={run} loading={runBenchmark.isPending} fullWidth>
              Run benchmark
            </Button>
          </Grid.Col>
        </Grid>
        {runBenchmark.error && (
          <Alert color="red" mt="sm">
            {(runBenchmark.error as Error).message}
          </Alert>
        )}
      </Card>

      <Card withBorder padding="md" mt="md">
        <Title order={4}>Benchmark history</Title>
        {isLoading && <Text c="dimmed" mt="sm">Loading…</Text>}
        {!isLoading && benchmarks.length === 0 && (
          <Text c="dimmed" mt="sm">
            No benchmarks yet.
          </Text>
        )}
        <Table mt="sm" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Strategy / profile</Table.Th>
              <Table.Th>Concurrency</Table.Th>
              <Table.Th>Queries</Table.Th>
              <Table.Th>Status</Table.Th>
              <Table.Th>p50</Table.Th>
              <Table.Th>p95</Table.Th>
              <Table.Th>Throughput</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {benchmarks.map((benchmark) => (
              <Table.Tr
                key={benchmark.id}
                onClick={() =>
                  setExpandedId(
                    expandedId === benchmark.id ? null : benchmark.id,
                  )
                }
                style={{ cursor: "pointer" }}
              >
                <Table.Td>
                  {benchmark.strategy} / {benchmark.ranking_profile}
                </Table.Td>
                <Table.Td>{benchmark.concurrency}</Table.Td>
                <Table.Td>
                  {benchmark.query_count} (+{benchmark.warmup_count} warmup)
                </Table.Td>
                <Table.Td>
                  <Badge
                    color={STATUS_COLORS[benchmark.status] ?? "gray"}
                    variant="light"
                  >
                    {benchmark.status}
                  </Badge>
                </Table.Td>
                <Table.Td>
                  {benchmark.stats.p50_ms !== undefined
                    ? `${benchmark.stats.p50_ms} ms`
                    : "–"}
                </Table.Td>
                <Table.Td>
                  {benchmark.stats.p95_ms !== undefined
                    ? `${benchmark.stats.p95_ms} ms`
                    : "–"}
                </Table.Td>
                <Table.Td>
                  {benchmark.stats.throughput_qps !== undefined
                    ? `${benchmark.stats.throughput_qps} qps`
                    : "–"}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>

        {expandedId &&
          benchmarks
            .filter((b) => b.id === expandedId)
            .map((benchmark) => (
              <Card
                key={benchmark.id}
                withBorder
                padding="md"
                radius="md"
                mt="md"
              >
                <Group justify="space-between">
                  <Text fw={500}>
                    {benchmark.strategy} / {benchmark.ranking_profile} ·{" "}
                    {benchmark.query_count} queries @ concurrency{" "}
                    {benchmark.concurrency}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {String(benchmark.environment.platform ?? "")} · python{" "}
                    {String(benchmark.environment.python ?? "")} ·{" "}
                    {String(benchmark.environment.embedding_model ?? "")}
                  </Text>
                </Group>
                {benchmark.error && (
                  <Alert color="red" mt="sm">
                    {benchmark.error}
                  </Alert>
                )}
                <StatsTiles benchmark={benchmark} />
                <Text size="xs" c="dimmed" mt="sm">
                  wall time {benchmark.stats.wall_seconds ?? "–"} s · measured
                  samples {benchmark.stats.count ?? "–"} · latencies are
                  client-side end-to-end timings
                </Text>
              </Card>
            ))}
      </Card>
    </>
  );
}
