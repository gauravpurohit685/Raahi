"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export function useInvalidateAllRaahi() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries();
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    retry: 4,
    retryDelay: (attempt) => Math.min(2_000 * 2 ** attempt, 10_000),
    refetchInterval: (query) => query.state.data ? false : 15_000,
  });
}

export function useScenarios() {
  return useQuery({ queryKey: ["scenarios"], queryFn: api.scenarios, retry: 1 });
}

export function usePlansCompare(baseline = "S1") {
  return useQuery({
    queryKey: ["plansCompare", baseline],
    queryFn: () => api.comparePlans(baseline),
    retry: 1,
  });
}

export function useRouteGeometry(plan = "D") {
  return useQuery({
    queryKey: ["routeGeometry", plan],
    queryFn: () => api.routeGeometry(plan),
    retry: 1,
  });
}

export function useRiderAssignments(plan = "D", riderId = "all") {
  return useQuery({
    queryKey: ["riderAssignments", plan, riderId],
    queryFn: () => api.riderAssignments(plan, riderId),
    retry: 1,
  });
}

export function useConsolidation(plan = "D") {
  return useQuery({
    queryKey: ["consolidation", plan],
    queryFn: () => api.consolidation(plan),
    retry: 1,
  });
}

export function useRiskPredictions(plan = "D") {
  return useQuery({
    queryKey: ["riskPredictions", plan],
    queryFn: () => api.riskPredictions(plan),
    retry: 1,
  });
}

export function useCostBreakdown(plan = "D") {
  return useQuery({
    queryKey: ["costBreakdown", plan],
    queryFn: () => api.costBreakdown(plan),
    retry: 1,
  });
}

export function useSnapshots() {
  return useQuery({ queryKey: ["snapshots"], queryFn: api.snapshots, retry: 1 });
}

export function useRiderOutcomes() {
  return useQuery({ queryKey: ["riderOutcomes"], queryFn: api.riderOutcomes, retry: 1 });
}

export function useBenchmarks() {
  return useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks, retry: 1 });
}

export function useSimState(pollWhenRunning = true) {
  return useQuery({
    queryKey: ["simState"],
    queryFn: api.simState,
    retry: 1,
    refetchInterval: (q) => {
      if (!pollWhenRunning) return false;
      const st = q.state.data?.status;
      return st === "running" ? 1_500 : false;
    },
  });
}

export function useCustomerTokens() {
  return useQuery({ queryKey: ["customerTokens"], queryFn: api.customerTokens, retry: 1 });
}

export function useDemoMode() {
  return useQuery({ queryKey: ["demoMode"], queryFn: api.demoModeState, retry: 1 });
}

export function useBusinessRoi() {
  return useQuery({ queryKey: ["businessRoi"], queryFn: api.businessRoiDefault, retry: 1 });
}

export function useGeoAnalytics(plan = "D", riderId = "all", minSampleSize = 3) {
  return useQuery({
    queryKey: ["geoAnalytics", plan, riderId, minSampleSize],
    queryFn: () => api.geoAnalytics(plan, riderId, minSampleSize),
    retry: 1,
  });
}
