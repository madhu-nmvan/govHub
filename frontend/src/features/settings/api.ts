import { request } from "@/shared/api/client";

/** What the server is willing to say about its own credentials: a flag and a
 *  four-character tail. There is no shape of request that returns a key. */
export interface ProviderInfo {
  id: "stub" | "azure_openai" | "gemini";
  label: string;
  configured: boolean;
  description: string;
}

/** Every provider the server may name as live. Wider than `ProviderInfo["id"]`
 *  because `ehap` is an environment-only provider (ADR-0001): the server may
 *  report it as the live `provider`, but it never appears as a card in the
 *  `providers[]` array — that array is the panel's picker, and EHAP is
 *  selected through the environment, not the UI. */
export type Provider = ProviderInfo["id"] | "ehap";

export interface AiSettings {
  provider: Provider;
  providers: ProviderInfo[];
  azure: {
    apiKeySet: boolean;
    apiKeyHint: string | null;
    endpoint: string;
    deployment: string;
    apiVersion: string;
  };
  gemini: { apiKeySet: boolean; apiKeyHint: string | null; model: string };
}

/** `null` means "leave alone"; `""` means "clear". The panel never resends a
 *  key it cannot read, so an unchanged key field must send null. */
export interface AiSettingsPatch {
  provider?: string | null;
  azureApiKey?: string | null;
  azureEndpoint?: string | null;
  azureDeployment?: string | null;
  azureApiVersion?: string | null;
  geminiApiKey?: string | null;
  geminiModel?: string | null;
}

export interface TestResult {
  ok: boolean;
  provider: string;
  message: string;
}

export const settingsApi = {
  get: () => request<AiSettings>("/settings/ai"),
  save: (patch: AiSettingsPatch) =>
    request<AiSettings>("/settings/ai", { method: "PUT", body: JSON.stringify(patch) }),
  test: (provider?: string) =>
    request<TestResult>("/settings/ai/test", {
      method: "POST",
      body: JSON.stringify({ provider: provider ?? null }),
    }),
};
