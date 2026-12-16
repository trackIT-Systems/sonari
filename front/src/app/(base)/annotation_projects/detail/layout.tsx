"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect } from "react";
import { toast } from "react-hot-toast";

import Loading from "@/app/loading";
import ProjectHeader from "@/components/annotation_projects/AnnotationProjectHeader";
import { StageProvider } from "@/components/stages/StageContext";
import TagScopeContext from "@/components/tags/TagScopeContext";
import useAnnotationProject from "@/hooks/api/useAnnotationProject";

import AnnotationProjectContext from "./context";

export default function Layout({ children }: { children: ReactNode }) {
  const params = useSearchParams();
  const router = useRouter();

  const id = params.get("annotation_project_id");

  // All hooks must be called before any conditional returns
  const project = useAnnotationProject({
    id: id ? parseInt(id) : 0,
    enabled: id != null,
  });

  // Handle side effects (toast and navigation) in useEffect
  useEffect(() => {
    if (id == null) {
      toast.error("Annotation project not specified.");
      router.push("/annotation_projects/");
    }
  }, [id, router]);

  useEffect(() => {
    if (!project.isLoading && (project.isError || project.data == null)) {
      toast.error(`Annotation project not found. ${project.isError}`);
      router.push("/annotation_projects/");
    }
  }, [project.isLoading, project.isError, project.data, router]);

  // Handle conditional cases after all hooks have been called
  if (id == null) {
    return null;
  }

  if (project.isLoading) {
    return <Loading />;
  }

  if (project.isError || project.data == null) {
    return null;
  }

  return (
    <AnnotationProjectContext.Provider value={project.data}>
      <TagScopeContext.Provider value={project.data.id}>
      <StageProvider annotationProject={project.data}>
      <div className="flex min-h-0 min-w-0 flex-col h-screen">
        <div className="flex-none">
          <ProjectHeader annotationProject={project.data} />
        </div>
        <div className="min-h-0 min-w-0 flex-1 overflow-auto p-4">
          {children}
        </div>
      </div>
      </StageProvider>
      </TagScopeContext.Provider>
    </AnnotationProjectContext.Provider>
  );
}
