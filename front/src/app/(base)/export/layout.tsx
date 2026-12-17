"use client";
import { type ReactNode } from "react";

import ExportHeader from "@/components/export/ExportHeader";
import AppFooter from "@/components/navigation/AppFooter";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-0 min-w-0 flex-col h-screen">
      <div className="flex-none">
        <ExportHeader />
      </div>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto">
        <div className="flex-1 px-4 py-4 lg:px-6">{children}</div>
        <AppFooter />
      </div>
    </div>
  );
}
