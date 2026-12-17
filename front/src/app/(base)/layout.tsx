"use client";
import { type ReactNode } from "react";

import { usePathname } from "next/navigation";

import AppFooter from "@/components/navigation/AppFooter";
import { SideMenu } from "@/components/navigation/SideMenu";
import { AuthProvider, useAuth } from "@/components/auth/AuthContext";
import { AuthGuard } from "@/components/auth/AuthGuard";
import { ReleaseNotesProvider } from "@/components/ReleaseNotesProvider";
import { SpeciesDisplayProvider } from "@/components/tags/SpeciesDisplayContext";
import UserContext from "./context";

function AuthenticatedContent({ children }: { children: ReactNode }) {
  // Get user from AuthContext - AuthGuard ensures this is available
  const { user } = useAuth();
  // Project detail and export pages scroll inside their own full-height layout, which places the footer.
  const pathname = usePathname() ?? "";
  const ownsFooter =
    pathname.startsWith("/annotation_projects/detail") || pathname.startsWith("/export");

  // AuthGuard ensures user is loaded before this component renders
  if (!user) {
    return null;
  }

  return (
    <UserContext.Provider value={user}>
      <SpeciesDisplayProvider display={user.species_display}>
        <ReleaseNotesProvider userId={user.id}>
          <div className="flex h-full min-w-0 w-full">
            <SideMenu />
            {ownsFooter ? (
              <div className="min-w-0 flex-1 h-full">{children}</div>
            ) : (
              <div className="flex min-h-screen min-w-0 flex-1 flex-col">
                <div className="flex-1">{children}</div>
                <AppFooter />
              </div>
            )}
          </div>
        </ReleaseNotesProvider>
      </SpeciesDisplayProvider>
    </UserContext.Provider>
  );
}

export default function BaseLayout({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <AuthGuard>
        <AuthenticatedContent>
          {children}
        </AuthenticatedContent>
      </AuthGuard>
    </AuthProvider>
  );
} 