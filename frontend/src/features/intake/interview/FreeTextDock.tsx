import { useRef, useState } from "react";
import { IconArrowUp, IconPaperclip } from "@/shared/ui/icons";

interface FreeTextDockProps {
  disabled?: boolean;
  busy?: boolean;
  placeholder?: string;
  onSend: (text: string) => void;
  onFiles?: (files: File[]) => void;
}

/**
 * The always-available free-text box.
 *
 * Deliberately not scoped to the question on screen: what the submitter types
 * goes to the interview agent, which decides what it actually answers — the
 * question being asked, several other pending ones, both, or neither.
 */
export function FreeTextDock({ disabled, busy, placeholder, onSend, onFiles }: FreeTextDockProps) {
  const [text, setText] = useState("");
  const taRef = useRef<HTMLTextAreaElement>(null);

  function grow() {
    const el = taRef.current;
    if (!el) return;
    el.style.height = "20px";
    el.style.height = `${Math.min(el.scrollHeight, 92)}px`;
  }

  function send() {
    const v = text.trim();
    if (!v || disabled) return;
    setText("");
    requestAnimationFrame(grow);
    onSend(v);
  }

  return (
    <div className="dock free compact-chat-dock">
      {onFiles && (
        <label className="dock-attach" title="Attach an optional supporting document" aria-label="Attach an optional supporting document">
          <IconPaperclip size={17} />
          <input
            type="file"
            accept=".docx,.pptx,.pdf"
            multiple
            hidden
            disabled={disabled}
            onChange={(event) => {
              const files = Array.from(event.target.files ?? []);
              event.target.value = "";
              if (files.length) onFiles(files);
            }}
          />
        </label>
      )}
      <textarea
        ref={taRef}
        rows={1}
        value={text}
        disabled={disabled}
        placeholder={placeholder ?? "Or just say it in your own words…"}
        onChange={(e) => {
          setText(e.target.value);
          grow();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            send();
          }
        }}
      />
      <button className="send" disabled={disabled || !text.trim()} onClick={send} aria-label="Send message">
        {busy ? <span className="spinner-ring sm inv" /> : <IconArrowUp size={14} />}
      </button>
    </div>
  );
}
