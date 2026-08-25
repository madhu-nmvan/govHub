import { useLayoutEffect, useRef } from "react";
import dashboardCss from "@/shared/theme/vendor/dashboard.css?url";
import operationsCss from "@/shared/theme/vendor/operations.css?url";
import frontendShellCss from "@/shared/theme/vendor/frontend-shell.css?url";
import designBrandCss from "@/shared/theme/vendor/design-brand.css?url";
import designEdsCss from "@/shared/theme/vendor/design-eds.css?url";
import elevanceBrandCss from "@/shared/theme/styles/elevance-brand.css?url";
import adnanThemeCss from "@/shared/theme/styles/adnan-theme.css?url";
import modernTreatmentsCss from "@/shared/theme/styles/modern-treatments.css?url";
import navigationMotionCss from "@/shared/theme/styles/navigation-motion.css?url";

// Adnan 2 is fixed globally by main.tsx. The demo's treatment-selector layers
// are intentionally absent so these workspaces cannot drift to another skin.
const shared = [
  frontendShellCss,
  designBrandCss,
  designEdsCss,
  elevanceBrandCss,
  adnanThemeCss,
  modernTreatmentsCss,
  navigationMotionCss,
];
const styles = {
  dashboard: [dashboardCss, ...shared],
  taskforce: [dashboardCss, operationsCss, ...shared],
  admin: [dashboardCss, operationsCss, ...shared],
};

export default function ReferenceStyles({ page, bodyClass = "" }) {
  const originalBodyClass = useRef(null);

  useLayoutEffect(() => {
    const links = (styles[page] || shared).map((href) => {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = href;
      link.dataset.govhubReferenceStyle = page;
      document.head.appendChild(link);
      return link;
    });
    return () => {
      links.forEach((link) => link.remove());
    };
  }, [page]);

  useLayoutEffect(() => {
    if (originalBodyClass.current == null) originalBodyClass.current = document.body.className;
    document.body.className = bodyClass;
  }, [bodyClass]);

  useLayoutEffect(() => () => {
    document.body.className = originalBodyClass.current || "";
  }, []);

  return null;
}
