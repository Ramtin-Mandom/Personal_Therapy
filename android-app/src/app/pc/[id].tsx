import { useLocalSearchParams } from 'expo-router';

import { PcChat } from '@/screens/pc-chat';

export default function PcChatScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  // A new key per ID, so moving from one chat to another starts from a clean screen.
  return <PcChat key={id} id={id ?? 'new'} />;
}
