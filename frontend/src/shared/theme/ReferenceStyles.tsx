import { useLayoutEffect, useRef } from "react";
import dashboardCss from "@/shared/theme/vendor/dashboard.css?url";
import frontendShellCss from "@/shared/theme/vendor/frontend-shell.css?url";
import designBrandCss from "@/shared/theme/vendor/design-brand.css?url";
import designEdsCss from "@/shared/theme/vendor/design-eds.css?url";
import authCss from "@/shared/theme/styles/auth.css?url";
import elevanceBrandCss from "@/shared/theme/styles/elevance-brand.css?url";
import adnanThemeCss from "@/shared/theme/styles/adnan-theme.css?url";
import modernTreatmentsCss from "@/shared/theme/styles/modern-treatments.css?url";
import navigationMotionCss from "@/shared/theme/styles/navigation-motion.css?url";
import workspaceSidebarCss from "@/shared/theme/styles/workspace-sidebar.css?url";

const styles = {
  auth: [authCss, elevanceBrandCss],
  dashboard: [
    dashboardCss,
    frontendShellCss,
    designBrandCss,
    designEdsCss,
    elevanceBrandCss,
    adnanThemeCss,
    modernTreatmentsCss,
    navigationMotionCss,
    workspaceSidebarCss,
  ],
};

/** Loads the exact authored demo styles only while the matching surface lives. */
export default function ReferenceStyles({
  page,
  bodyClass = "",
}: {
  page: keyof typeof styles;
  bodyClass?: string;
}) {
  const originalBodyClass = useRef<string | null>(null);

  useLayoutEffect(() => {
    const links = styles[page].map((href) => {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = href;
      link.dataset.govhubExactStyle = page;
      document.head.appendChild(link);
      return link;
    });
    return () => links.forEach((link) => link.remove());
  }, [page]);

  useLayoutEffect(() => {
    if (originalBodyClass.current == null) originalBodyClass.current = document.body.className;
    document.body.className = bodyClass;
  }, [bodyClass]);

  useLayoutEffect(() => () => {
    document.body.className = originalBodyClass.current ?? "";
  }, []);

  return null;
}
