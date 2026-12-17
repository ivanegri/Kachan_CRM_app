import React from "react";
import { TemplateComponent } from "@/types/crm";

export function WhatsAppBubblePreview({
  name,
  components,
}: {
  name: string;
  components: TemplateComponent[];
}) {
  const header = components.find((c) => c.type?.toUpperCase() === "HEADER");
  const body = components.find((c) => c.type?.toUpperCase() === "BODY");
  const footer = components.find((c) => c.type?.toUpperCase() === "FOOTER");
  const buttonsComp = components.find((c) => c.type?.toUpperCase() === "BUTTONS");

  return (
    <div className="rounded-xl bg-[#efeae2] p-4 border border-slate-200">
      <div className="mx-auto max-w-sm rounded-lg bg-white p-3 shadow-sm">
        {header?.text && (
          <p className="mb-1.5 text-sm font-bold text-slate-900">{header.text}</p>
        )}
        <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
          {body?.text || `Prévia do template "${name}"`}
        </p>
        {footer?.text && (
          <p className="mt-2 text-[11px] text-slate-500">{footer.text}</p>
        )}
        <div className="mt-1 text-right text-[10px] text-slate-400">10:30 ✓✓</div>
      </div>

      {buttonsComp?.buttons && buttonsComp.buttons.length > 0 && (
        <div className="mx-auto mt-1.5 max-w-sm space-y-1">
          {buttonsComp.buttons.map((btn, i) => (
            <div
              key={`${btn.text}-${i}`}
              className="rounded-lg bg-white py-2 text-center text-xs font-medium text-[#00a884] shadow-sm"
            >
              {btn.text}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
