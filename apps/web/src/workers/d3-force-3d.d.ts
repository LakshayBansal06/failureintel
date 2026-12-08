declare module "d3-force-3d" {
  // Minimal typings for the subset used by the layout worker.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  type Any = any;
  export function forceSimulation(nodes?: Any[], dims?: number): Any;
  export function forceLink(links?: Any[]): Any;
  export function forceManyBody(): Any;
  export function forceX(x?: number | ((d: Any) => number)): Any;
  export function forceY(y?: number | ((d: Any) => number)): Any;
  export function forceZ(z?: number | ((d: Any) => number)): Any;
}
