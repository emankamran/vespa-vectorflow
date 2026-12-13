/** Settings: read-only environment view — backend, Vespa (query API only —
 * admin endpoints are never exposed to the frontend), model, dataset. */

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
import { useJudgmentInfo } from "../api/evaluations";
import { useProfiles } from "../api/search";
import { useSystemStatus } from "../api/system";

export default function Settings() {
  const statusQuery = useSystemStatus();
  const profilesQuery = useProfiles();
  const judgmentQuery = useJudgmentInfo("techdocs-v1");

  const status = statusQuery.data;

  return (
    <Stack gap="md">
      <Title order={2}>Settings</Title>
      <Text c="dimmed">
        Read-only environment view. Vespa is reached exclusively through the
        backend&apos;s query/document APIs — admin endpoints are never exposed
        to the frontend (SRS §9).
      </Text>

      {statusQuery.isPending && <Loader aria-label="loading settings" />}
      {statusQuery.isError && (
        <Alert color="red" title="Backend unreachable">
          {(statusQuery.error as Error).message}
        </Alert>
      )}

      {status && (
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <Card withBorder padding="md">
            <Text size="sm" c="dimmed">
              Application
            </Text>
            <Text fw={700}>{status.backend.app_name}</Text>
            <Group mt="xs">
              <Badge variant="light" color={status.backend.status === "up" ? "green" : "red"}>
                backend {status.backend.status}
              </Badge>
              <Badge variant="light">v{status.backend.app_version}</Badge>
            </Group>
          </Card>
          <Card withBorder padding="md">
            <Text size="sm" c="dimmed">
              Search engine
            </Text>
            <Text fw={700}>Vespa (query API)</Text>
            <Group mt="xs">
              <Badge variant="light" color={status.vespa.status === "up" ? "green" : "red"}>
                {status.vespa.status}
              </Badge>
              <Text size="xs" c="dimmed">
                {status.vespa.document_count ?? "?"} documents
              </Text>
            </Group>
          </Card>
          <Card withBorder padding="md">
            <Text size="sm" c="dimmed">
              Embedding model
            </Text>
            <Text fw={700}>{status.embedding_model.model_name}</Text>
            <Group mt="xs">
              <Badge
                variant="light"
                color={status.embedding_model.status === "up" ? "green" : "red"}
              >
                {status.embedding_model.status}
              </Badge>
            </Group>
          </Card>
        </SimpleGrid>
      )}

      <Card withBorder padding="md">
        <Group justify="space-between">
          <Title order={4}>Evaluation dataset</Title>
          <Text size="sm" c="dimmed">
            {judgmentQuery.data?.queries ?? "…"} queries ·{" "}
            {judgmentQuery.data?.judgments ?? "…"} judgments · source{" "}
            {judgmentQuery.data?.judgment_source ?? "…"}
          </Text>
        </Group>
      </Card>

      <Card withBorder padding="md">
        <Title order={4}>Ranking profiles (deployed schema)</Title>
        <Table mt="sm" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Profile</Table.Th>
              <Table.Th>Strategies</Table.Th>
              <Table.Th>Parameters</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(profilesQuery.data?.profiles ?? []).map((profile) => (
              <Table.Tr key={profile.name}>
                <Table.Td>{profile.name}</Table.Td>
                <Table.Td>{profile.strategies.join(", ")}</Table.Td>
                <Table.Td>
                  {profile.parameters.length === 0
                    ? "—"
                    : profile.parameters
                        .map((parameter) => parameter.name)
                        .join(", ")}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        <Text size="xs" c="dimmed" mt="sm">
          Fusion parameters are query-time inputs; the deployed defaults are
          never modified by playground or experiment runs (SRS FR-05).
        </Text>
      </Card>
    </Stack>
  );
}
