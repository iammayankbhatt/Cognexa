"use client";

import { HardDrive } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { useActiveModel } from "@/lib/tutor/use-tutor";

/** Shown when the tutor's answers come from a model on the server's own machine (Ollama). */
export function LocalModelBadge() {
  const model = useActiveModel().data;
  if (!model?.local) return null;
  return (
    <Badge variant="outline" className="text-accent" title={`Answers come from ${model.model}`}>
      <HardDrive aria-hidden /> Local model
    </Badge>
  );
}
