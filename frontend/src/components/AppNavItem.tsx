import { useNavigate, useLocation } from "react-router-dom";
import { NavLink, Image } from "@mantine/core";
import {
  IconDeviceMobile,
  IconCoin,
  IconKeyboard,
  IconWorld,
  IconFileDescription,
  IconLanguage,
  IconCash,
  IconMessage,
  IconChartBar,
  IconChecks,
  IconSwords,
  IconBulb,
  IconTargetArrow,
  IconPhoto,
  IconFlask,
  IconSparkles,
} from "@tabler/icons-react";
import type { Icon } from "@tabler/icons-react";

export interface AppSubRoute {
  path: string;
  label: string;
  icon: Icon;
}

interface AppNavItemProps {
  app: { id: number; name: string; icon_url: string | null };
  basePath?: string;
  subRoutes?: AppSubRoute[];
  onNavigate?: () => void;
}

const APPLE_SUB_ROUTES: AppSubRoute[] = [
  { path: "growth", label: "Growth", icon: IconBulb },
  { path: "pricing", label: "Pricing", icon: IconCoin },
  { path: "keywords", label: "Keywords", icon: IconKeyboard },
  { path: "availability", label: "Availability", icon: IconWorld },
  { path: "metadata", label: "Metadata", icon: IconFileDescription },
  { path: "listing", label: "Listing Optimizer", icon: IconSparkles },
  { path: "aso-check", label: "ASO Check", icon: IconChecks },
  { path: "cross-localization", label: "Cross-Loc", icon: IconLanguage },
  { path: "reviews", label: "Reviews", icon: IconMessage },
  { path: "compare", label: "Compare", icon: IconPhoto },
  { path: "experiments", label: "Experiments", icon: IconFlask },
  { path: "paid-search", label: "Paid Search", icon: IconTargetArrow },
  { path: "visibility", label: "Visibility", icon: IconChartBar },
  { path: "clash", label: "App Clash", icon: IconSwords },
  { path: "revenuecat", label: "RevenueCat", icon: IconCash },
];

export const PLAY_SUB_ROUTES: AppSubRoute[] = [
  { path: "listing", label: "Listing", icon: IconFileDescription },
];

export default function AppNavItem({
  app,
  basePath = `/apps/${app.id}`,
  subRoutes = APPLE_SUB_ROUTES,
  onNavigate,
}: AppNavItemProps) {
  const navigate = useNavigate();
  const location = useLocation();

  const isActive = location.pathname.startsWith(`${basePath}/`);

  const icon = app.icon_url ? (
    <Image src={app.icon_url} alt={app.name} w={20} h={20} radius={4} />
  ) : (
    <IconDeviceMobile size={20} />
  );

  return (
    <NavLink
      label={app.name}
      leftSection={icon}
      active={isActive}
      defaultOpened={isActive}
      childrenOffset={32}
    >
      {subRoutes.map((sub) => {
        const path = `${basePath}/${sub.path}`;
        return (
          <NavLink
            key={sub.path}
            label={sub.label}
            leftSection={<sub.icon size={16} />}
            active={location.pathname === path}
            onClick={() => {
              navigate(path);
              onNavigate?.();
            }}
          />
        );
      })}
    </NavLink>
  );
}
