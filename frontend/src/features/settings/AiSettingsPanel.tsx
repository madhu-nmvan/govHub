import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { IconAlert, IconCheck, IconX } from "@/shared/ui/icons";
import { cn } from "@/shared/lib/format";
import { settingsApi } from "@/features/settings/api";
import type { AiSettingsPatch, Provider, TestResult } from "@/features/settings/api";

/**
 * Where the AI provider is chosen and its key is set.
 *
 * A key field that arrives pre-filled with dots is a lie about what the
 * server will accept — leave it untouched and some apps clear the key, others
 * keep it, and you cannot tell which by looking. So the field starts EMPTY
 * with the stored key's last four characters shown beside it as a label:
 * blank means "keep what you have", typing means "replace it".
 *
 * Test is separate from Save on purpose. Saving proves a string reached the
 * server; only a round trip proves the credential works, and collapsing the
 * two would report success for a typo'd key.
 */
export function AiSettingsPanel({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["settings", "ai"], queryFn: settingsApi.get });

  // Wider than the panel's picker (which only ever shows Azure and Gemini
  // cards) so a live `ehap` provider — an environment-only selection, see
  // ADR-0001 — can round-trip through this state without narrowing. When
  // `choice` holds `"ehap"`, no card is highlighted and no credential fields
  // render, which is the behaviour the ADR documents.
  const [choice, setChoice] = useState<Provider | null>(null);
  const [azureKey, setAzureKey] = useState("");
  const [azureEndpoint, setAzureEndpoint] = useState("");
  const [azureDeployment, setAzureDeployment] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [geminiModel, setGeminiModel] = useState("");
  const [result, setResult] = useState<TestResult | null>(null);

  // Azure OpenAI and Gemini only — this panel is for picking which one backs
  // the app, not for turning the model off. Filtered here rather than on the
  // server so `/settings/ai`'s own shape stays a complete, honest list of
  // what the backend actually supports.
  const providers = (data?.providers ?? []).filter((p) => p.id !== "stub");

  // Seed the non-secret fields once the server's state arrives. Secrets are
  // deliberately not seeded — see the note above. If the server's own
  // default is the excluded stub provider, fall back to whichever real
  // provider is first rather than preselecting a choice with no button.
  useEffect(() => {
    if (!data) return;
    setChoice((c) => c ?? (data.provider !== "stub" ? data.provider : providers[0]?.id ?? null));
    setAzureEndpoint((v) => v || data.azure.endpoint);
    setAzureDeployment((v) => v || data.azure.deployment);
    setGeminiModel((v) => v || data.gemini.model);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  const save = useMutation({
    mutationFn: (patch: AiSettingsPatch) => settingsApi.save(patch),
    onSuccess: (next) => {
      qc.setQueryData(["settings", "ai"], next);
      setAzureKey("");
      setGeminiKey("");
      setResult(null);
    },
  });

  const test = useMutation({
    mutationFn: (provider: string) => settingsApi.test(provider),
    onSuccess: setResult,
  });

  if (!data || !choice) return null;

  function commit() {
    save.mutate({
      provider: choice,
      // Empty string means untouched here, so send null — "leave alone".
      azureApiKey: azureKey ? azureKey : null,
      azureEndpoint: choice === "azure_openai" ? azureEndpoint : null,
      azureDeployment: choice === "azure_openai" ? azureDeployment : null,
      geminiApiKey: geminiKey ? geminiKey : null,
      geminiModel: choice === "gemini" ? geminiModel : null,
    });
  }

  const busy = save.isPending || test.isPending;

  return (
    <>
      <div className="stg-scrim" onClick={onClose} />
      <div className="stg" role="dialog" aria-label="AI provider settings">
        <header className="stg-head">
          <div>
            <b>Configuration</b>
            <span>
              Document extraction, answer matching, and the free-text assistant all run through this.
              Everything else works without it.
            </span>
          </div>
          <button className="stg-x" onClick={onClose} aria-label="Close">
            <IconX size={13} />
          </button>
        </header>

        <div className="stg-body">
          <div className="stg-choices">
            {providers.map((p) => (
              <button
                key={p.id}
                className={cn("stg-choice", choice === p.id && "on")}
                onClick={() => {
                  setChoice(p.id);
                  setResult(null);
                }}
              >
                <span className="stg-choice-top">
                  <b>{p.label}</b>
                  {p.configured ? (
                    <span className="stg-tag ok">
                      <IconCheck size={9} /> ready
                    </span>
                  ) : (
                    <span className="stg-tag">needs a key</span>
                  )}
                </span>
                <s>{p.description}</s>
              </button>
            ))}
          </div>

          {choice === "azure_openai" && (
            <div className="stg-fields">
              <Field
                label="API key"
                hint={data.azure.apiKeySet ? `stored ${data.azure.apiKeyHint} — leave blank to keep it` : undefined}
                value={azureKey}
                onChange={setAzureKey}
                placeholder={data.azure.apiKeySet ? "•••• (unchanged)" : "Paste your Azure OpenAI key"}
                secret
              />
              <Field
                label="Endpoint"
                value={azureEndpoint}
                onChange={setAzureEndpoint}
                placeholder="https://your-resource.openai.azure.com"
              />
              <Field
                label="Deployment"
                hint="The deployment name, not the model name"
                value={azureDeployment}
                onChange={setAzureDeployment}
                placeholder="gpt-4o"
              />
            </div>
          )}

          {choice === "gemini" && (
            <div className="stg-fields">
              <Field
                label="API key"
                hint={
                  data.gemini.apiKeySet
                    ? `stored ${data.gemini.apiKeyHint} — leave blank to keep it`
                    : "From Google AI Studio"
                }
                value={geminiKey}
                onChange={setGeminiKey}
                placeholder={data.gemini.apiKeySet ? "•••• (unchanged)" : "Paste your Gemini API key"}
                secret
              />
              <Field
                label="Model"
                value={geminiModel}
                onChange={setGeminiModel}
                placeholder="gemini-2.0-flash"
              />
            </div>
          )}

          {result && (
            <div className={cn("stg-result", result.ok ? "ok" : "no")}>
              {result.ok ? <IconCheck size={12} /> : <IconAlert size={12} />}
              <span>{result.message}</span>
            </div>
          )}
        </div>

        <footer className="stg-foot">
          <span className="stg-where">Stored in backend/.env — never sent to the browser.</span>
          <div className="stg-actions">
            <button className="stg-test" disabled={busy} onClick={() => test.mutate(choice)}>
              {test.isPending ? "Testing…" : "Test connection"}
            </button>
            <button className="stg-save" disabled={busy} onClick={commit}>
              {save.isPending ? "Publishing…" : "Publish changes"}
            </button>
          </div>
        </footer>
      </div>
    </>
  );
}

function Field({
  label,
  hint,
  value,
  onChange,
  placeholder,
  secret,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  secret?: boolean;
}) {
  return (
    <label className="stg-field">
      <span className="stg-label">
        {label}
        {hint && <em>{hint}</em>}
      </span>
      <input
        className="ctl-input"
        type={secret ? "password" : "text"}
        value={value}
        placeholder={placeholder}
        spellCheck={false}
        autoComplete="off"
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}
