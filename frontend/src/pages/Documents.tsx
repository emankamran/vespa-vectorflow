/** Documents page (SRS FR-01): upload, job tracking, list, delete, stats. */

import { notifications } from "@mantine/notifications";
import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Card,
  FileInput,
  Group,
  Modal,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { IconTrash } from "@tabler/icons-react";
import { useState } from "react";
import type { DocumentSummary } from "../api/documents";
import {
  useDeleteDocument,
  useDocuments,
  useDocumentStats,
  useJobs,
  useUploadDocuments,
} from "../api/documents";

const PAGE_SIZE = 20;

const STATUS_COLOR: Record<string, string> = {
  pending: "gray",
  processing: "blue",
  indexed: "green",
  failed: "red",
  duplicate: "orange",
};

export default function Documents() {
  const [page, setPage] = useState(0);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [confirmDelete, setConfirmDelete] = useState<DocumentSummary | null>(null);

  const documentsQuery = useDocuments(
    PAGE_SIZE,
    page * PAGE_SIZE,
    categoryFilter.trim() || undefined,
  );
  const jobsQuery = useJobs(20);
  const statsQuery = useDocumentStats();

  const uploadMutation = useUploadDocuments();
  const deleteMutation = useDeleteDocument();

  const upload = async () => {
    if (files.length === 0) return;
    const result = await uploadMutation.mutateAsync(files);
    notifications.show({
      message: `${result.jobs.length} upload job(s) accepted`,
      color: "blue",
    });
    setFiles([]);
  };

  const doDelete = async () => {
    if (!confirmDelete) return;
    try {
      await deleteMutation.mutateAsync(confirmDelete.id);
      notifications.show({ message: "Document deleted", color: "green" });
    } catch (error) {
      notifications.show({
        message: (error as Error).message,
        color: "red",
      });
    }
    setConfirmDelete(null);
  };

  const documents = documentsQuery.data?.documents ?? [];
  const total = documentsQuery.data?.total ?? 0;

  return (
    <Stack gap="md">
      <Title order={2}>Documents</Title>

      <Group grow gap="md" align="flex-start">
        <Card withBorder padding="md">
          <Stack gap="sm">
            <Text fw={500}>Upload documents</Text>
            <Text size="xs" c="dimmed">
              PDF, TXT, Markdown or CSV; duplicate content is detected by hash.
            </Text>
            <FileInput
              multiple
              value={files}
              onChange={(value) => setFiles(value ?? [])}
              placeholder="Choose files..."
              accept=".pdf,.txt,.md,.csv"
            />
            <Button onClick={upload} loading={uploadMutation.isPending} disabled={files.length === 0}>
              Upload {files.length > 0 ? `(${files.length})` : ""}
            </Button>
          </Stack>
        </Card>

        <Card withBorder padding="md">
          <Stack gap="xs">
            <Text fw={500}>Index statistics</Text>
            <Group gap="sm">
              <Badge size="lg" variant="light" color="blue">
                {statsQuery.data?.total_documents ?? "..."} documents
              </Badge>
              {(statsQuery.data?.categories ?? []).map((c) => (
                <Badge key={c.category} variant="outline">
                  {c.category}: {c.count}
                </Badge>
              ))}
            </Group>
          </Stack>
        </Card>
      </Group>

      <Card withBorder padding="md">
        <Stack gap="sm">
          <Group justify="space-between">
            <Text fw={500}>Indexed documents</Text>
            <TextInput
              size="xs"
              placeholder="Filter by category"
              value={categoryFilter}
              onChange={(e) => {
                setCategoryFilter(e.currentTarget.value);
                setPage(0);
              }}
            />
          </Group>
          {documentsQuery.isError && (
            <Alert color="red">Failed to load documents: {(documentsQuery.error as Error).message}</Alert>
          )}
          <Table striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Title</Table.Th>
                <Table.Th>Category</Table.Th>
                <Table.Th>Type</Table.Th>
                <Table.Th>File</Table.Th>
                <Table.Th></Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {documents.map((doc) => (
                <Table.Tr key={doc.id}>
                  <Table.Td>{doc.title}</Table.Td>
                  <Table.Td>{doc.category}</Table.Td>
                  <Table.Td>{doc.doc_type}</Table.Td>
                  <Table.Td>
                    <Text size="xs" c="dimmed" truncate maw={200}>
                      {doc.source_filename}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <ActionIcon
                      color="red"
                      variant="subtle"
                      aria-label={`Delete ${doc.title}`}
                      onClick={() => setConfirmDelete(doc)}
                    >
                      <IconTrash size={16} />
                    </ActionIcon>
                  </Table.Td>
                </Table.Tr>
              ))}
              {documents.length === 0 && (
                <Table.Tr>
                  <Table.Td colSpan={5}>
                    <Text c="dimmed" ta="center">
                      No documents indexed yet
                    </Text>
                  </Table.Td>
                </Table.Tr>
              )}
            </Table.Tbody>
          </Table>
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {total} total
            </Text>
            <Group>
              <Button size="xs" variant="default" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button
                size="xs"
                variant="default"
                disabled={(page + 1) * PAGE_SIZE >= total}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </Group>
          </Group>
        </Stack>
      </Card>

      <Card withBorder padding="md">
        <Stack gap="sm">
          <Text fw={500}>Recent ingestion jobs</Text>
          <Table striped highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>File</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Detail</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {(jobsQuery.data ?? []).map((job) => (
                <Table.Tr key={job.id}>
                  <Table.Td>{job.filename}</Table.Td>
                  <Table.Td>
                    <Badge color={STATUS_COLOR[job.status] ?? "gray"} variant="light">
                      {job.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Text size="xs" c={job.status === "failed" ? "red" : "dimmed"}>
                      {job.error ?? (job.document_id ? `doc ${job.document_id.slice(0, 8)}` : "")}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Stack>
      </Card>

      <Modal
        opened={confirmDelete !== null}
        onClose={() => setConfirmDelete(null)}
        title="Delete document"
      >
        <Stack gap="md">
          <Text size="sm">
            Delete <b>{confirmDelete?.title}</b> from the index? This cannot be
            undone.
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConfirmDelete(null)}>
              Cancel
            </Button>
            <Button color="red" onClick={doDelete} loading={deleteMutation.isPending}>
              Delete
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
