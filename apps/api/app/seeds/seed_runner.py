import asyncio
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_seeds_dir
from app.core.database import AsyncSessionLocal, engine, init_database_schema
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.science import ScienceRef


def _load_json(filename: str) -> Any:
    path = get_seeds_dir() / filename
    return json.loads(path.read_text(encoding="utf-8"))


async def seed_database(session: AsyncSession) -> dict[str, int]:
    """Idempotently upsert science_refs, roadmap_nodes, and learning_units."""
    science_items: list[dict[str, Any]] = _load_json("science_refs_seed.json")
    roadmap_payload: dict[str, Any] = _load_json("roadmap_seed.json")

    nodes_data: list[dict[str, Any]] = roadmap_payload["nodes"]
    units_by_slug: dict[str, list[dict[str, Any]]] = roadmap_payload[
        "learning_units"
    ]

    known_slugs = {item["slug"] for item in nodes_data}
    for item in nodes_data:
        for prereq in item.get("prerequisites", []):
            if prereq not in known_slugs:
                raise ValueError(
                    f"Node '{item['slug']}' references unknown prerequisite '{prereq}'."
                )

    # 1. Upsert ScienceRef records
    existing_refs_result = await session.execute(select(ScienceRef))
    existing_refs = {
        ref.principle_tag: ref for ref in existing_refs_result.scalars().all()
    }

    for ref_data in science_items:
        tag = ref_data["principle_tag"]
        ref = existing_refs.get(tag)
        if ref is None:
            ref = ScienceRef(
                authors=ref_data["authors"],
                year=ref_data["year"],
                title=ref_data["title"],
                principle_tag=tag,
                summary=ref_data["summary"],
                ui_tip=ref_data["ui_tip"],
            )
            session.add(ref)
            existing_refs[tag] = ref
        else:
            ref.authors = ref_data["authors"]
            ref.year = ref_data["year"]
            ref.title = ref_data["title"]
            ref.summary = ref_data["summary"]
            ref.ui_tip = ref_data["ui_tip"]

    await session.flush()

    # 2. Upsert RoadmapNode records
    existing_nodes_result = await session.execute(select(RoadmapNode))
    existing_nodes = {
        node.slug: node for node in existing_nodes_result.scalars().all()
    }

    for node_data in nodes_data:
        slug = node_data["slug"]
        node = existing_nodes.get(slug)
        if node is None:
            node = RoadmapNode(
                slug=slug,
                title=node_data["title"],
                phase=node_data["phase"],
                description=node_data["description"],
                prerequisites=node_data["prerequisites"],
                is_core=node_data["is_core"],
                position_x=float(node_data["position_x"]),
                position_y=float(node_data["position_y"]),
            )
            session.add(node)
            existing_nodes[slug] = node
        else:
            node.title = node_data["title"]
            node.phase = node_data["phase"]
            node.description = node_data["description"]
            node.prerequisites = node_data["prerequisites"]
            node.is_core = node_data["is_core"]
            node.position_x = float(node_data["position_x"])
            node.position_y = float(node_data["position_y"])

    await session.flush()

    # 3. Upsert LearningUnit records
    existing_units_result = await session.execute(select(LearningUnit))
    existing_units = {
        (u.node_id, u.unit_type, u.order_index): u
        for u in existing_units_result.scalars().all()
    }

    total_units = 0
    for slug, unit_list in units_by_slug.items():
        node = existing_nodes.get(slug)
        if node is None:
            raise ValueError(
                f"Learning units reference unknown node slug '{slug}'."
            )

        for unit_data in unit_list:
            key = (node.id, unit_data["unit_type"], unit_data["order_index"])
            unit = existing_units.get(key)
            if unit is None:
                unit = LearningUnit(
                    node_id=node.id,
                    unit_type=unit_data["unit_type"],
                    order_index=unit_data["order_index"],
                    content_json=unit_data["content_json"],
                    rubric_json=unit_data.get("rubric_json", {}),
                )
                session.add(unit)
                existing_units[key] = unit
            else:
                unit.content_json = unit_data["content_json"]
                unit.rubric_json = unit_data.get("rubric_json", {})
            total_units += 1

    await session.commit()
    return {
        "science_refs": len(science_items),
        "roadmap_nodes": len(nodes_data),
        "learning_units": total_units,
    }


async def _main() -> None:
    try:
        if engine.dialect.name == "sqlite":
            await init_database_schema()
        async with AsyncSessionLocal() as session:
            counts = await seed_database(session)
            print(
                f"Seed completed successfully: "
                f"{counts['roadmap_nodes']} roadmap nodes, "
                f"{counts['learning_units']} learning units, "
                f"{counts['science_refs']} science references."
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
