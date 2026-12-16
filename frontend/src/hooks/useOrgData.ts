import { request } from "../api/client";
import type { Label, Member } from "../api/types";
import { useAsync } from "./useAsync";

export function useMembers() {
  return useAsync(() => request<Member[]>("/api/v1/organizations/current/members"), []);
}

export function useLabels() {
  return useAsync(() => request<Label[]>("/api/v1/labels"), []);
}
