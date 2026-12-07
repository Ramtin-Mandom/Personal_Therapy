import { Redirect } from 'expo-router';

import AppTabs from '@/components/app-tabs';
import { useReflection } from '@/state/reflection-store';

/** The tabs need a login to the PC; logging out (or an ended login) returns to the login screen. */
export default function TabLayout() {
  const { connection } = useReflection();
  if (!connection) return <Redirect href="/login" />;
  return <AppTabs />;
}
