/** Overview dashboard: system status, index stats, queries executed,
 * evaluation summary (real measured relevance) and benchmark summary. */

import type { ReactNode } from "react";
import {
  Alert,
  Badge,
  Card,
  Group,
  Loader,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
} from "@mantine/core";
import { useBenchmarks } from "../api/benchmarks";
import { useDocumentStats } from "../api/documents";
import { useEvaluations } from "../api/evaluations";
import { useExperiments } from "../api/experiments";
import { useSystemStatus } from "../api/system";

function StatusBadge({ state }: { state: "up" | "down" }) {
  return (
    <Badge color={state === "up" ? "green" : "red"} variant="light">
      {state}
    </Badge>
  );
}

function StatCard({
  label,
  value,
  children,
}: {
  label: string;
  value: string;
  children?: ReactNode;
}) {
  return (
    <Card shadow="sm" padding="md" withBorder>
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text fw={700} size="xl">
        {value}
      </Text>
      {children}
    </Card>
  );
}

export default function Overview() {
  const statusQuery = useSystemStatus();
  const statsQuery = useDocumentStats();
  const evaluationsQuery = useEvaluations(false);
  const experimentsQuery = useExperiments(false);
  const benchmarksQuery = useBenchmarks(false);

  const { data, isPending, isError, error, refetch } = statusQuery;

  // Best completed evaluation per (strategy, profile) — real measured
  // relevance numbers only (SRS: never fabricated).
  const completed = (evaluationsQuery.data?.evaluations ?? []).filter(
    (evaluation) => evaluation.status === "completed",
  );
  const bestByStrategy = new Map<string, { profile: string; ndcg: number; mrr: number; p: number }>();
  for (const evaluation of completed) {
    const key = `${evaluation.retrieval_strategy}`;
    const current = bestByStrategy.get(key);
    const ndcg = evaluation.metrics.ndcg_at_k ?? 0;
    if (!current || ndcg > current.ndcg) {
      bestByStrategy.set(key, {
        profile: evaluation.ranking_profile,
        ndcg,
        mrr: evaluation.metrics.reciprocal_rank ?? 0,
        p: evaluation.metrics.precision_at_k ?? 0,
      });
    }
  }
  const experimentCount = experimentsQuery.data?.experiments.length ?? 0;
  const latestBenchmark = (benchmarksQuery.data?.benchmarks ?? []).find(
    (benchmark) => benchmark.status === "completed",
  );

  return (
    <Stack gap="md">
      <Title order={2}>Overview</Title>

      {isPending && <Loader aria-label="loading system status" />}

      {isError && (
        <Alert color="red" title="Backend unreachable">
          {(error as Error).message}{" "}
          <Text
            component="a"
            role="button"
            td="underline"
            onClick={() => refetch()}
          >
            Retry
          </Text>
        </Alert>
      )}

      {data && (
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <StatCard label="Backend" value={data.backend.app_version}>
            <Group justify="space-between" mt="xs">
              <Text size="xs" c="dimmed">
                {data.backend.app_name}
              </Text>
              <StatusBadge state={data.backend.status} />
            </Group>
          </StatCard>

          <StatCard
            label="Vespa"
            value={String(data.vespa.document_count ?? "?")}
          >
            <Group justify="space-between" mt="xs">
              <Text size="xs" c="dimmed">
                documents indexed
              </Text>
              <StatusBadge state={data.vespa.status} />
            </Group>
          </StatCard>

          <StatCard
            label="Embedding model"
            value={data.embedding_model.model_name.split("/").pop() ?? ""}
          >
            <Group justify="space-between" mt="xs">
              <Text size="xs" c="dimmed">
                {data.embedding_model.library_available
                  ? "library loaded"
                  : "library unavailable"}
              </Text>
              <StatusBadge state={data.embedding_model.status} />
            </Group>
          </StatCard>

          <StatCard label="Searches executed" value={String(data.queries_executed)} />
          <StatCard
            label="Ingested (all time)"
            value={String(statsQuery.data?.jobs.indexed ?? "?")}
          >
            <Text size="xs" c="dimmed" mt="xs">
              duplicates {statsQuery.data?.jobs.duplicate ?? 0} | failures{" "}
              {statsQuery.data?.jobs.failed ?? 0}
            </Text>
          </StatCard>
          <StatCard
            label="Categories"
            value={String(statsQuery.data?.categories.length ?? "?")}
          >
            <Group gap={4} mt="xs" wrap="wrap">
              {(statsQuery.data?.categories ?? []).slice(0, 6).map((c) => (
                <Badge key={c.category} size="sm" variant="outline">
                  {c.category}: {c.count}
                </Badge>
              ))}
            </Group>
          </StatCard>
        </SimpleGrid>
      )}

      <Text size="sm" c="dimmed">
        Relevance analytics (NDCG/MRR), experiment history and performance
        charts appear here as Phases 5-7 land, driven by real evaluation and
        benchmark data.
      </Text>

      <Card withBorder padding="md">
        <Group justify="space-between">
          <Title order={4}>Relevance summary (best completed runs)</Title>
          <Text size="sm" c="dimmed">
            {completed.length} completed evaluations · {experimentCount}{" "}
            experiments
          </Text>
        </Group>
        {bestByStrategy.size === 0 ? (
          <Text c="dimmed" mt="sm">
            No completed evaluation runs yet — run one on the Evaluations page.
          </Text>
        ) : (
          <Table mt="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Strategy</Table.Th>
                <Table.Th>Best profile</Table.Th>
                <Table.Th>NDCG@10</Table.Th>
                <Table.Th>P@10</Table.Th>
                <Table.Th>MRR</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {["lexical", "vector", "hybrid"].map((strategy) => {
                const best = bestByStrategy.get(strategy);
                if (!best) return null;
                return (
                  <Table.Tr key={strategy}>
                    <Table.Td>{strategy}</Table.Td>
                    <Table.Td>{best.profile}</Table.Td>
                    <Table.Td>{best.ndcg.toFixed(3)}</Table.Td>
                    <Table.Td>{best.p.toFixed(3)}</Table.Td>
                    <Table.Td>{best.mrr.toFixed(3)}</Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        )}
      </Card>

      <Card withBorder padding="md">
        <Title order={4}>Latest benchmark</Title>
        {latestBenchmark ? (
          <Group mt="sm" gap="lg">
            <Text size="sm">
              {latestBenchmark.strategy} / {latestBenchmark.ranking_profile}
            </Text>
            <Badge variant="light" color="blue">
              p50 {latestBenchmark.stats.p50_ms ?? "–"} ms
            </Badge>
            <Badge variant="light" color="blue">
              p95 {latestBenchmark.stats.p95_ms ?? "–"} ms
            </Badge>
            <Badge variant="light" color="blue">
              {latestBenchmark.stats.throughput_qps ?? "–"} qps @ concurrency{" "}
              {latestBenchmark.concurrency}
            </Badge>
          </Group>
        ) : (
          <Text c="dimmed" mt="sm">
            No completed benchmarks yet — run one in the Performance Lab.
          </Text>
        )}
      </Card>
    </Stack>
  );
}
