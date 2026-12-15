import { createContext } from "react";

import type { AnnotationProject } from "@/types";

const AnnotationProjectContext = createContext<AnnotationProject>({
  name: "",
  description: "",
  created_on: new Date(),
  id: -1,
  is_guided_tour: false,
  tag_scope: "auto",
  has_call_boxes: true,
  default_stage: "passes",
  has_stages: false,
});

export default AnnotationProjectContext;
