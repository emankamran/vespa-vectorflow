import { Anchor, Container, Group, Title } from "@mantine/core";
import { Link, Route, Routes } from "react-router-dom";
import Documents from "./pages/Documents";
import Evaluations from "./pages/Evaluations";
import Experiments from "./pages/Experiments";
import Overview from "./pages/Overview";
import PerformanceLab from "./pages/PerformanceLab";
import RankingPlayground from "./pages/RankingPlayground";
import SearchExplorer from "./pages/SearchExplorer";
import Settings from "./pages/Settings";

const NAV_ITEMS = [
  { to: "/", label: "Overview" },
  { to: "/search", label: "Search Explorer" },
  { to: "/documents", label: "Documents" },
  { to: "/playground", label: "Ranking Playground" },
  { to: "/evaluations", label: "Evaluations" },
  { to: "/experiments", label: "Experiments" },
  { to: "/performance", label: "Performance Lab" },
  { to: "/settings", label: "Settings" },
] as const;

function NavBar() {
  return (
    <Group gap="md" wrap="wrap" p="md" style={{ borderBottom: "1px solid var(--mantine-color-default-border)" }}>
      <Title order={4} mr="xl">
        SearchLab
      </Title>
      {NAV_ITEMS.map((item) => (
        <Anchor key={item.to} component={Link} to={item.to}>
          {item.label}
        </Anchor>
      ))}
    </Group>
  );
}

export default function App() {
  return (
    <>
      <NavBar />
      <Container size="xl" py="md">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/search" element={<SearchExplorer />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/playground" element={<RankingPlayground />} />
          <Route path="/evaluations" element={<Evaluations />} />
          <Route path="/experiments" element={<Experiments />} />
          <Route path="/performance" element={<PerformanceLab />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </Container>
    </>
  );
}
