import { data } from "@/lib";
export async function load() {
  const m = await import("./lazy");
  return [data, m];
}
