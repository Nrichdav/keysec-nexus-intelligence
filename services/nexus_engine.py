# ============================================================
# KEYSEC Nexus Intelligence — Nexus / Link Analysis Engine
# File: services/nexus_engine.py
# ============================================================
# Builds and queries the entity relationship graph using
# NetworkX. Provides: shortest paths, network centrality,
# cluster detection, risk propagation, and visualization data.
# ============================================================

import json
import logging
from typing import Any
from datetime import datetime, timezone

import networkx as nx

logger = logging.getLogger(__name__)


class NexusEngine:
    """
    Link analysis engine powered by NetworkX.

    Builds a directed weighted graph from NexusLink records
    and provides analytical methods for corrections intelligence.

    Usage:
        engine = NexusEngine(app.config)
        engine.build_graph()                          # Load from DB
        paths = engine.find_paths(entity_a, entity_b) # Shortest paths
        risks = engine.propagate_risk(entity_id)       # Risk scores
        data  = engine.to_vis_json(entity_ids)         # UI graph data
    """

    def __init__(self, config: dict):
        self.max_depth         = config.get("NEXUS_MAX_DEPTH", 4)
        self.min_edge_weight   = config.get("NEXUS_MIN_EDGE_WEIGHT", 1.0)
        self.high_risk_threshold = config.get("NEXUS_HIGH_RISK_THRESHOLD", 7.5)

        # Directed graph: edges are directional (A knows B != B knows A)
        # We add reverse edges for bidirectional links during build.
        self.graph = nx.DiGraph()
        self._built_at = None
        self._entity_cache = {}   # id -> entity dict for fast lookup

    # ============================================================
    # GRAPH CONSTRUCTION
    # ============================================================

    def build_graph(self) -> "NexusEngine":
        """
        Load all active entities and links from the database
        and construct the NetworkX graph.

        Call this once per request or cache the engine instance.
        Returns self for chaining.
        """
        from models.entity import Entity
        from models.nexus import NexusLink

        self.graph.clear()
        self._entity_cache.clear()

        # --- Add entity nodes ---
        entities = Entity.query.filter_by(is_deleted=False).all()
        for e in entities:
            self.graph.add_node(
                e.id,
                entity_id=e.id,
                display_name=e.display_name,
                entity_type=e.entity_type,
                risk_score=e.risk_score,
                risk_level=e.risk_level,
                doc_number=e.doc_number or "",
                housing_unit=e.housing_unit or "",
                gang_affiliation=e.gang_affiliation or "",
                status=e.status,
            )
            self._entity_cache[e.id] = {
                "id": e.id,
                "display_name": e.display_name,
                "entity_type": e.entity_type,
                "risk_score": e.risk_score,
                "risk_level": e.risk_level,
                "doc_number": e.doc_number or "",
            }

        # --- Add relationship edges ---
        links = NexusLink.query.filter_by(is_active=True).all()
        for link in links:
            edge_data = {
                "link_id": link.id,
                "link_type": link.link_type,
                "weight": max(link.strength * link.risk_multiplier, self.min_edge_weight),
                "strength": link.strength,
                "is_confirmed": link.is_confirmed,
            }
            self.graph.add_edge(link.source_entity_id, link.target_entity_id, **edge_data)

            # Add reverse edge for bidirectional links
            if link.is_bidirectional:
                self.graph.add_edge(link.target_entity_id, link.source_entity_id, **edge_data)

        self._built_at = datetime.now(timezone.utc)
        logger.info(
            f"NexusEngine graph built | "
            f"nodes={self.graph.number_of_nodes()} | "
            f"edges={self.graph.number_of_edges()}"
        )
        return self

    # ============================================================
    # PATH ANALYSIS
    # ============================================================

    def find_paths(
        self,
        source_id: int,
        target_id: int,
        max_paths: int = 5,
    ) -> list[dict]:
        """
        Find all simple paths between two entities up to max_depth hops.

        Returns:
            List of path dicts, sorted by total weight (highest risk first):
            [
                {
                    "nodes": [entity_id, ...],
                    "node_labels": ["Name1", ...],
                    "hops": 2,
                    "total_weight": 8.5,
                    "edges": [{link_type, weight}, ...],
                }
            ]
        """
        if source_id not in self.graph or target_id not in self.graph:
            return []

        try:
            raw_paths = list(nx.all_simple_paths(
                self.graph,
                source=source_id,
                target=target_id,
                cutoff=self.max_depth,
            ))
        except nx.NetworkXError:
            return []

        results = []
        for path in raw_paths[:max_paths * 3]:   # Oversample before sorting
            edges_detail = []
            total_weight = 0.0

            for i in range(len(path) - 1):
                edge = self.graph.get_edge_data(path[i], path[i+1]) or {}
                w = edge.get("weight", 1.0)
                total_weight += w
                edges_detail.append({
                    "from": path[i],
                    "to": path[i+1],
                    "link_type": edge.get("link_type", "unknown"),
                    "weight": round(w, 2),
                })

            results.append({
                "nodes": path,
                "node_labels": [
                    self._entity_cache.get(n, {}).get("display_name", str(n))
                    for n in path
                ],
                "hops": len(path) - 1,
                "total_weight": round(total_weight, 2),
                "edges": edges_detail,
            })

        # Sort by total weight descending (highest risk path first)
        results.sort(key=lambda x: x["total_weight"], reverse=True)
        return results[:max_paths]

    def shortest_path(self, source_id: int, target_id: int) -> dict | None:
        """
        Find the shortest path between two entities.
        Returns None if no path exists.
        """
        try:
            path = nx.shortest_path(self.graph, source=source_id, target=target_id)
            paths = self.find_paths(source_id, target_id, max_paths=1)
            return paths[0] if paths else None
        except nx.NetworkXNoPath:
            return None
        except nx.NodeNotFound:
            return None

    def degrees_of_separation(self, source_id: int, target_id: int) -> int:
        """
        Return the minimum number of hops between two entities.
        Returns -1 if no path exists.
        """
        try:
            return nx.shortest_path_length(self.graph, source=source_id, target=target_id)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return -1

    # ============================================================
    # NEIGHBORHOOD / SUBGRAPH
    # ============================================================

    def get_neighborhood(
        self,
        entity_id: int,
        depth: int = 2,
    ) -> dict:
        """
        Return all entities within `depth` hops of an entity.

        Returns:
            {
                "center": entity_id,
                "nodes": [...entity dicts...],
                "edges": [...edge dicts...],
            }
        """
        if entity_id not in self.graph:
            return {"center": entity_id, "nodes": [], "edges": []}

        # BFS to collect all nodes within depth
        visited = {entity_id}
        frontier = {entity_id}

        for _ in range(depth):
            next_frontier = set()
            for node in frontier:
                neighbors = set(self.graph.successors(node)) | set(self.graph.predecessors(node))
                next_frontier.update(neighbors - visited)
            visited.update(next_frontier)
            frontier = next_frontier

        # Build subgraph
        subgraph = self.graph.subgraph(visited)

        nodes = []
        for node_id in subgraph.nodes:
            node_data = dict(subgraph.nodes[node_id])
            node_data["id"] = node_id
            node_data["is_center"] = (node_id == entity_id)
            nodes.append(node_data)

        edges = []
        seen_edges = set()
        for src, tgt, data in subgraph.edges(data=True):
            key = tuple(sorted([src, tgt]))
            if key not in seen_edges:
                edges.append({
                    "source": src,
                    "target": tgt,
                    "link_type": data.get("link_type", "unknown"),
                    "weight": round(data.get("weight", 1.0), 2),
                    "is_confirmed": data.get("is_confirmed", False),
                })
                seen_edges.add(key)

        return {
            "center": entity_id,
            "center_name": self._entity_cache.get(entity_id, {}).get("display_name", ""),
            "nodes": nodes,
            "edges": edges,
            "total_nodes": len(nodes),
            "total_edges": len(edges),
        }

    # ============================================================
    # CENTRALITY & INFLUENCE
    # ============================================================

    def compute_centrality(self, top_n: int = 20) -> list[dict]:
        """
        Compute network centrality scores to identify key influencers.

        Uses degree centrality + betweenness centrality combined.
        High centrality = entity is a hub / broker in the network.

        Returns:
            List of top N entities sorted by combined centrality score.
        """
        if self.graph.number_of_nodes() < 2:
            return []

        try:
            degree      = nx.degree_centrality(self.graph)
            betweenness = nx.betweenness_centrality(self.graph, normalized=True)
            in_degree   = nx.in_degree_centrality(self.graph)
        except Exception as e:
            logger.error(f"Centrality computation failed: {e}")
            return []

        results = []
        for node_id in self.graph.nodes:
            combined = (
                degree.get(node_id, 0) * 0.3 +
                betweenness.get(node_id, 0) * 0.5 +
                in_degree.get(node_id, 0) * 0.2
            )
            entity = self._entity_cache.get(node_id, {})
            results.append({
                "entity_id": node_id,
                "display_name": entity.get("display_name", str(node_id)),
                "entity_type": entity.get("entity_type", "unknown"),
                "risk_score": entity.get("risk_score", 0.0),
                "degree_centrality": round(degree.get(node_id, 0), 4),
                "betweenness_centrality": round(betweenness.get(node_id, 0), 4),
                "combined_score": round(combined, 4),
                "connection_count": self.graph.degree(node_id),
            })

        results.sort(key=lambda x: x["combined_score"], reverse=True)
        return results[:top_n]

    # ============================================================
    # RISK PROPAGATION
    # ============================================================

    def propagate_risk(self, entity_id: int, depth: int = 2) -> dict:
        """
        Propagate risk scores through the network from an entity.
        Entities connected to high-risk individuals receive elevated scores.

        Returns:
            Dict mapping entity_id -> propagated_risk_score
        """
        if entity_id not in self.graph:
            return {}

        base_risk = self.graph.nodes[entity_id].get("risk_score", 0.0)
        propagated = {entity_id: base_risk}

        frontier = [(entity_id, base_risk, 0)]
        visited = {entity_id}

        while frontier:
            current_id, current_risk, current_depth = frontier.pop(0)
            if current_depth >= depth:
                continue

            for neighbor in self.graph.successors(current_id):
                if neighbor in visited:
                    continue

                edge = self.graph.get_edge_data(current_id, neighbor) or {}
                multiplier = edge.get("weight", 1.0) / 10.0  # Normalize 0-1
                decay = 0.5 ** (current_depth + 1)            # Exponential decay with depth
                neighbor_risk = current_risk * multiplier * decay

                propagated[neighbor] = round(max(
                    propagated.get(neighbor, 0.0),
                    neighbor_risk
                ), 2)

                visited.add(neighbor)
                frontier.append((neighbor, neighbor_risk, current_depth + 1))

        return propagated

    # ============================================================
    # CLUSTER DETECTION
    # ============================================================

    def find_clusters(self) -> list[dict]:
        """
        Detect connected clusters/groups in the network.
        Useful for identifying gang networks and criminal organizations.

        Returns:
            List of cluster dicts sorted by size (largest first).
        """
        # Use weakly connected components (ignores edge direction)
        undirected = self.graph.to_undirected()
        components = list(nx.connected_components(undirected))

        clusters = []
        for i, component in enumerate(sorted(components, key=len, reverse=True)):
            member_data = []
            total_risk = 0.0

            for node_id in component:
                entity = self._entity_cache.get(node_id, {})
                risk = entity.get("risk_score", 0.0)
                total_risk += risk
                member_data.append({
                    "entity_id": node_id,
                    "display_name": entity.get("display_name", str(node_id)),
                    "risk_score": risk,
                })

            avg_risk = total_risk / len(component) if component else 0.0
            max_risk = max((m["risk_score"] for m in member_data), default=0.0)

            clusters.append({
                "cluster_id": i + 1,
                "size": len(component),
                "entity_ids": list(component),
                "members": member_data,
                "avg_risk_score": round(avg_risk, 2),
                "max_risk_score": round(max_risk, 2),
                "is_high_risk": max_risk >= self.high_risk_threshold,
            })

        return clusters

    # ============================================================
    # VISUALIZATION DATA
    # ============================================================

    def to_vis_json(
        self,
        entity_ids: list[int] = None,
        depth: int = 2,
    ) -> dict:
        """
        Export graph data in a format ready for vis.js / D3.js rendering.

        Args:
            entity_ids: If provided, return only the subgraph around these entities.
                        If None, return the full graph (be careful with large datasets).
            depth:      Neighborhood depth when entity_ids is provided.

        Returns:
            {"nodes": [...], "edges": [...]}
        """
        if entity_ids:
            # Build subgraph from neighborhoods of all specified entities
            all_node_ids = set()
            for eid in entity_ids:
                neighborhood = self.get_neighborhood(eid, depth=depth)
                all_node_ids.update(n["id"] for n in neighborhood["nodes"])
            subgraph = self.graph.subgraph(all_node_ids)
        else:
            subgraph = self.graph

        # Node risk colors for visualization
        risk_colors = {
            "critical": "#dc2626",   # red-600
            "high":     "#ea580c",   # orange-600
            "medium":   "#ca8a04",   # yellow-600
            "low":      "#16a34a",   # green-600
        }

        entity_type_shapes = {
            "inmate":    "circle",
            "staff":     "square",
            "visitor":   "triangle",
            "associate": "diamond",
            "gang":      "star",
            "location":  "hexagon",
            "unknown":   "circle",
        }

        nodes = []
        for node_id, data in subgraph.nodes(data=True):
            nodes.append({
                "id": node_id,
                "label": data.get("display_name", str(node_id)),
                "title": (
                    f"DOC#: {data.get('doc_number','N/A')}\n"
                    f"Type: {data.get('entity_type','')}\n"
                    f"Risk: {data.get('risk_level','')}\n"
                    f"Unit: {data.get('housing_unit','')}"
                ),
                "color": risk_colors.get(data.get("risk_level", "low"), "#16a34a"),
                "shape": entity_type_shapes.get(data.get("entity_type", "unknown"), "circle"),
                "size": 20 + (data.get("risk_score", 0) * 2),
                "risk_score": data.get("risk_score", 0),
                "risk_level": data.get("risk_level", "low"),
                "entity_type": data.get("entity_type", "unknown"),
                "doc_number": data.get("doc_number", ""),
                "housing_unit": data.get("housing_unit", ""),
            })

        seen_edges = set()
        edges = []
        for src, tgt, data in subgraph.edges(data=True):
            key = tuple(sorted([src, tgt]))
            if key in seen_edges:
                continue
            seen_edges.add(key)

            edges.append({
                "id": f"{src}-{tgt}",
                "from": src,
                "to": tgt,
                "label": data.get("link_type", ""),
                "weight": round(data.get("weight", 1.0), 2),
                "is_confirmed": data.get("is_confirmed", False),
                "link_type": data.get("link_type", "unknown"),
                "color": "#4b5563" if data.get("is_confirmed") else "#1f2937",
                "dashes": not data.get("is_confirmed", False),
            })

        return {
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "built_at": self._built_at.isoformat() if self._built_at else None,
            }
        }

    # ============================================================
    # GRAPH STATS
    # ============================================================

    def get_stats(self) -> dict:
        """Return summary statistics about the current graph."""
        if self.graph.number_of_nodes() == 0:
            return {"nodes": 0, "edges": 0}

        risk_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for _, data in self.graph.nodes(data=True):
            level = data.get("risk_level", "low")
            risk_counts[level] = risk_counts.get(level, 0) + 1

        return {
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
            "risk_distribution": risk_counts,
            "density": round(nx.density(self.graph), 4),
            "clusters": len(list(nx.weakly_connected_components(self.graph))),
            "built_at": self._built_at.isoformat() if self._built_at else None,
        }

    def __repr__(self) -> str:
        return (
            f"<NexusEngine nodes={self.graph.number_of_nodes()} "
            f"edges={self.graph.number_of_edges()}>"
        )
