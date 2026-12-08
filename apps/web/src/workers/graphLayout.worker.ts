/// <reference lib="webworker" />
import { forceLink, forceManyBody, forceSimulation, forceX, forceY, forceZ } from "d3-force-3d";

/**
 * Force layout with TIME AS AN EXPLICIT AXIS: x is pinned (strongly) to the node's time, y/z are free.
 * Timeless vocabulary nodes (failure modes, symptoms, roles, locations) float near the centre with a weak pull.
 */
interface InNode {
  id: string;
  t: number | null; // 0..1 normalised time, null for timeless nodes
  type: string;
}
interface Msg {
  nodes: InNode[];
  links: { source: string; target: string }[];
  width: number;
  ticks: number;
}

self.onmessage = (e: MessageEvent<Msg>) => {
  const { nodes, links, width, ticks } = e.data;
  const sim = forceSimulation(
    nodes.map((n, i) => ({
      ...n,
      index: i,
      x: n.t == null ? 0 : (n.t - 0.5) * width,
      y: (Math.random() - 0.5) * 30,
      z: (Math.random() - 0.5) * 30,
    })),
    3,
  )
    .force(
      "link",
      forceLink(links)
        .id((d: InNode) => d.id)
        .distance(5)
        .strength(0.35),
    )
    .force("charge", forceManyBody().strength(-14).distanceMax(60))
    .force(
      "x",
      forceX((d: InNode) => (d.t == null ? 0 : (d.t - 0.5) * width)).strength((d: InNode) =>
        d.t == null ? 0.015 : 0.9,
      ),
    )
    .force("y", forceY(0).strength(0.012))
    .force("z", forceZ(0).strength(0.012))
    .stop();
  const n = nodes.length;
  const post = (done: boolean, k: number) => {
    const pos = new Float32Array(n * 3);
    sim.nodes().forEach((d: { x: number; y: number; z: number }, i: number) => {
      pos[i * 3] = d.x;
      pos[i * 3 + 1] = d.y;
      pos[i * 3 + 2] = d.z;
    });
    (self as unknown as Worker).postMessage({ positions: pos, done, progress: k / ticks }, [pos.buffer]);
  };
  for (let k = 1; k <= ticks; k++) {
    sim.tick();
    if (k % 40 === 0 && k < ticks) post(false, k);
  }
  post(true, ticks);
};
