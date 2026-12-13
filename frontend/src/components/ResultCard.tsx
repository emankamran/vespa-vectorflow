/** Search result card: title, highlighted snippet, score, signals. */

import {
  Accordion,
  Badge,
  Card,
  Group,
  Stack,
  Text,
} from "@mantine/core";
import type { SearchResultItem } from "../api/search";
import { snippetToHtml } from "../utils/snippet";

export function formatSignalValue(value: number): string {
  return value.toFixed(4);
}

export function ResultCard({ result }: { result: SearchResultItem }) {
  const signalNames = Object.keys(result.signals);
  return (
    <Card withBorder padding="sm" shadow="xs">
      <Stack gap="xs">
        <Group justify="space-between" wrap="wrap">
          <Text fw={600} size="lg">
            {result.title}
          </Text>
          <Group gap="xs">
            {result.category && (
              <Badge variant="light" color="grape">
                {result.category}
              </Badge>
            )}
            {result.doc_type && (
              <Badge variant="outline" color="gray">
                {result.doc_type}
              </Badge>
            )}
            <Badge color="blue" variant="filled">
              score {result.score.toFixed(4)}
            </Badge>
          </Group>
        </Group>

        {result.snippet && (
          <Text
            size="sm"
            c="dimmed"
            dangerouslySetInnerHTML={{
              __html: snippetToHtml(result.snippet),
            }}
          />
        )}

        {signalNames.length > 0 && (
          <Accordion variant="separated">
            <Accordion.Item value="signals">
              <Accordion.Control>
                <Text size="sm" c="dimmed">
                  Ranking signals ({signalNames.length})
                </Text>
              </Accordion.Control>
              <Accordion.Panel>
                <Stack gap={4}>
                  {signalNames
                    .slice()
                    .sort()
                    .map((name) => (
                      <Group key={name} justify="space-between" gap="xs">
                        <Text size="xs" ff="monospace">
                          {name}
                        </Text>
                        <Text size="xs" ff="monospace" c="dimmed">
                          {formatSignalValue(result.signals[name])}
                        </Text>
                      </Group>
                    ))}
                </Stack>
              </Accordion.Panel>
            </Accordion.Item>
          </Accordion>
        )}
      </Stack>
    </Card>
  );
}
