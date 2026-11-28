import fs from "node:fs";
import path from "node:path";
import NodeStudyClient from "./NodeStudyClient";

interface SeedNodeEntry {
  slug: string;
}

interface RoadmapSeedFile {
  nodes: SeedNodeEntry[];
}

export function generateStaticParams(): { slug: string }[] {
  const seedPath = path.resolve(
    process.cwd(),
    "../api/app/seeds/roadmap_seed.json"
  );
  const raw = fs.readFileSync(seedPath, "utf-8");
  const parsed = JSON.parse(raw) as RoadmapSeedFile;
  return parsed.nodes.map((node) => ({ slug: node.slug }));
}

export default function NodeStudyPage() {
  return <NodeStudyClient />;
}
