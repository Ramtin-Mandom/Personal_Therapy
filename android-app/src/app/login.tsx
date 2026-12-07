import { Redirect } from 'expo-router';

import { Login } from '@/screens/login';
import { useReflection } from '@/state/reflection-store';

export default function LoginScreen() {
  const { connection } = useReflection();
  if (connection) return <Redirect href="/" />;
  return <Login />;
}
