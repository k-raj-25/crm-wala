"use client";
import { useParams } from "next/navigation";
import { Suspense } from "react";
import { ErrorState } from "@crm/ui";
import { CustomFieldSettings, EmailSettings, BuiltInStatusStyle, FlatStatusSettings, LeadStatusSettings, PipelineSettings, TagSettings } from "@/components/settings/config";
import { AppearanceSettings } from "@/components/settings/appearance";
import { TrainingSettings } from "@/components/settings/training";
import { AiSettings } from "@/components/settings/ai";
import { LeadRoutingSettings } from "@/components/settings/lead-routing";
import { LeadVisibilitySettings } from "@/components/settings/lead-visibility";
import { ProjectAccessSettings } from "@/components/settings/project-access";
import { ReminderSettings } from "@/components/settings/reminders";
import { MotivationSettings } from "@/components/settings/motivation";
import { WelcomeSettings } from "@/components/settings/welcome";
import { AttendanceSettings } from "@/components/settings/attendance";
import { FirstCallSettings } from "@/components/leads/first-call";
import { QuietLeadsSettings } from "@/components/leads/quiet-leads";
import { RentalSettings } from "@/components/rentals/rentals";
import { AuditSettings, DataSettings } from "@/components/settings/data";
import { NotificationSettings, ProfileSettings, SecuritySettings } from "@/components/settings/personal";
import { RolesSettings, TeamSettings, WorkspaceSettings } from "@/components/settings/workspace";
import { InstallAppSettings } from "@/components/pwa/pwa";
import { useAccess } from "@/lib/queries";

const SECTIONS: Record<string, () => React.ReactNode> = {
  profile: () => <ProfileSettings />, notifications: () => <NotificationSettings />, security: () => <SecuritySettings />, workspace: () => <WorkspaceSettings />,
  team: () => <TeamSettings />, roles: () => <RolesSettings />, pipelines: () => <PipelineSettings />, "lead-statuses": () => <LeadStatusSettings />, "flat-statuses": () => <><BuiltInStatusStyle /><FlatStatusSettings /></>, "custom-fields": () => <CustomFieldSettings />,
  tags: () => <TagSettings />, email: () => <EmailSettings />, data: () => <DataSettings />, audit: () => <AuditSettings />, ai: () => <AiSettings />, reminders: () => <ReminderSettings />, motivation: () => <MotivationSettings />, welcome: () => <WelcomeSettings />, attendance: () => <AttendanceSettings />, "first-call": () => <FirstCallSettings />, "quiet-leads": () => <QuietLeadsSettings />, rentals: () => <RentalSettings />,
  "lead-assignment": () => <LeadRoutingSettings />, "lead-visibility": () => <LeadVisibilitySettings />, "project-access": () => <ProjectAccessSettings />, appearance: () => <AppearanceSettings />, install: () => <InstallAppSettings />, training: () => <TrainingSettings />,
};
export default function Page() {
  const { section } = useParams<{ section: string }>(); const { can } = useAccess();
  const render = SECTIONS[section];
  if (!render) return <ErrorState kind="generic" title="Page not found" description="That settings page doesn't exist." />;
  if (section === "audit" && !can("audit.read")) return <ErrorState kind="permission" />;
  return <Suspense>{render()}</Suspense>;
}
