import { readData, type AnomaliesFile, type Meta, type Quality, type Ridership, type RoutesFile, type Vehicle } from "@/lib-data";
import { buildCourses } from "./courses";

export async function loadCourses() {
  const [meta, routes, ridership, anomalies, vehicles, quality] = await Promise.all([
    readData<Meta>("meta.json"),
    readData<RoutesFile>("routes.json"),
    readData<Ridership>("ridership.json"),
    readData<AnomaliesFile>("anomalies.json"),
    readData<{ vehicles: Vehicle[] }>("vehicles.json"),
    readData<Quality>("quality.json"),
  ]);
  return buildCourses({ meta, routes: routes.routes, ridership, anomalies, vehicles: vehicles.vehicles, quality });
}
