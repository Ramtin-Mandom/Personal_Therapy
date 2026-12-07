import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type ScrollViewInstance,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/button';
import { Chip } from '@/components/chip';
import { FeelingPicker } from '@/components/feeling-picker';
import { MaxContentWidth, Radius, Spacing } from '@/constants/theme';
import { DEPTHS } from '@/data/sample';
import { useTheme } from '@/hooks/use-theme';
import { useReflection } from '@/state/reflection-store';

export function Talk() {
  const theme = useTheme();
  const router = useRouter();
  const { state, dispatch, send, stop } = useReflection();
  const { session, contexts } = state;
  const [draft, setDraft] = useState('');
  const [showOptions, setShowOptions] = useState(false);
  const scroll = useRef<ScrollViewInstance>(null);

  const hasUserText = session.messages.some((m) => m.speaker === 'you');
  const canSend = draft.trim().length > 0 && !!session.feeling && !session.pending && !session.ended;

  const onSend = () => {
    if (!canSend) return;
    send(draft.trim());
    setDraft('');
  };

  const onEnd = () => {
    dispatch({ type: 'endSession' });
    router.navigate('/summary');
  };

  return (
    <SafeAreaView edges={['top']} style={[styles.screen, { backgroundColor: theme.background }]}>
      {/* Android already resizes the window for the keyboard (softwareKeyboardLayoutMode: resize). */}
      <KeyboardAvoidingView
        style={styles.flex}
        enabled={Platform.OS === 'ios'}
        behavior="padding">
        {/* Header */}
        <View style={[styles.header, { borderBottomColor: theme.backgroundSelected }]}>
          <View style={styles.flex}>
            <Text style={[styles.title, { color: theme.text }]}>{session.title}</Text>
            <Text style={[styles.meta, { color: theme.textSecondary }]}>
              Saved on device · Local only · {session.depth}
            </Text>
          </View>
          <Button label="Help" variant="quiet" onPress={() => router.push('/help')} />
          <Button
            label="End session"
            variant="secondary"
            disabled={!hasUserText || session.ended}
            onPress={onEnd}
          />
        </View>

        {/* Session options */}
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: showOptions }}
          onPress={() => setShowOptions((v) => !v)}
          style={styles.optionsToggle}>
          <Text style={[styles.optionsLabel, { color: theme.accent }]}>
            Session options {showOptions ? '▴' : '▾'}
          </Text>
        </Pressable>
        {showOptions ? (
          <View style={styles.options}>
            <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>Depth</Text>
            <View style={styles.wrapRow}>
              {DEPTHS.map((depth) => (
                <Chip
                  key={depth}
                  label={depth}
                  selected={session.depth === depth}
                  onPress={() => dispatch({ type: 'setDepth', depth })}
                />
              ))}
            </View>
            <Text style={[styles.groupLabel, { color: theme.textSecondary }]}>
              Context ({session.contextIds.length})
            </Text>
            <View style={styles.wrapRow}>
              {contexts.map((context) => (
                <Chip
                  key={context.id}
                  label={context.name}
                  selected={session.contextIds.includes(context.id)}
                  onPress={() => dispatch({ type: 'toggleContext', contextId: context.id })}
                />
              ))}
            </View>
          </View>
        ) : null}

        {/* Transcript */}
        <ScrollView
          ref={scroll}
          style={styles.flex}
          contentContainerStyle={styles.transcript}
          keyboardShouldPersistTaps="handled"
          onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
          {session.messages.length === 0 ? (
            <View style={styles.empty}>
              <Text style={[styles.emptyTitle, { color: theme.text }]}>How are you feeling?</Text>
              <Text style={[styles.body, { color: theme.textSecondary }]}>
                Pick a feeling below, then write whatever is on your mind. For example: “I keep
                putting off my practice sheet.”
              </Text>
              <Text style={[styles.meta, { color: theme.textSecondary }]}>
                This is a test sample. Replies are pre-written and nothing leaves this phone.
              </Text>
            </View>
          ) : null}

          {session.messages.map((message) =>
            message.speaker === 'you' ? (
              <View key={message.id} style={styles.turn}>
                <Text style={[styles.speaker, { color: theme.textSecondary }]}>You</Text>
                <View style={[styles.userPanel, { backgroundColor: theme.backgroundElement }]}>
                  <Text style={[styles.body, { color: theme.text }]}>{message.text}</Text>
                </View>
              </View>
            ) : (
              <View key={message.id} style={styles.turn}>
                <Text style={[styles.speaker, { color: theme.textSecondary }]}>Reflection</Text>
                <Text style={[styles.body, { color: theme.text }]}>{message.text}</Text>
                {message.showHelp ? (
                  <Button
                    label="Open Help"
                    variant="primary"
                    onPress={() => router.push('/help')}
                    style={styles.inlineAction}
                  />
                ) : null}
              </View>
            ),
          )}

          {session.pending ? (
            <Text style={[styles.meta, { color: theme.textSecondary }]}>Preparing reply…</Text>
          ) : null}

          {session.ended ? (
            <View style={[styles.notice, { backgroundColor: theme.backgroundElement }]}>
              <Text style={[styles.body, { color: theme.text }]}>
                Session ended. The summary is saved on the Summary tab.
              </Text>
              <View style={styles.wrapRow}>
                <Button label="Open summary" onPress={() => router.navigate('/summary')} />
                <Button
                  label="Continue session"
                  variant="quiet"
                  onPress={() => dispatch({ type: 'continueSession' })}
                />
              </View>
            </View>
          ) : null}
        </ScrollView>

        {/* Composer */}
        <View style={[styles.composer, { borderTopColor: theme.backgroundSelected }]}>
          <FeelingPicker
            value={session.feeling}
            disabled={session.ended}
            onChange={(feeling) => dispatch({ type: 'setFeeling', feeling })}
          />
          <TextInput
            value={draft}
            onChangeText={setDraft}
            editable={!session.ended}
            placeholder="Write a message…"
            placeholderTextColor={theme.textSecondary}
            multiline
            accessibilityLabel="Message"
            style={[
              styles.input,
              { color: theme.text, borderColor: theme.border, backgroundColor: theme.background },
            ]}
          />
          <View style={styles.sendRow}>
            <Text style={[styles.meta, styles.flex, { color: theme.textSecondary }]}>
              {!session.feeling && draft.trim() ? 'Choose a feeling to send.' : ' '}
            </Text>
            {session.pending ? (
              <Button label="Stop" onPress={stop} />
            ) : (
              <Button label="Send" variant="primary" disabled={!canSend} onPress={onSend} />
            )}
          </View>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  flex: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
    borderBottomWidth: 1,
  },
  title: {
    fontSize: 20,
    fontWeight: '600',
  },
  meta: {
    fontSize: 14,
    lineHeight: 20,
  },
  optionsToggle: {
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
  },
  optionsLabel: {
    fontSize: 15,
    fontWeight: '600',
  },
  options: {
    paddingHorizontal: Spacing.three,
    paddingBottom: Spacing.two,
    gap: Spacing.two,
  },
  groupLabel: {
    fontSize: 14,
    fontWeight: '600',
  },
  wrapRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: Spacing.two,
  },
  transcript: {
    padding: Spacing.three,
    gap: Spacing.four,
    maxWidth: MaxContentWidth,
    width: '100%',
    alignSelf: 'center',
  },
  empty: {
    gap: Spacing.two,
    paddingTop: Spacing.five,
  },
  emptyTitle: {
    fontSize: 22,
    fontWeight: '600',
  },
  turn: {
    gap: Spacing.one,
    alignItems: 'flex-start',
  },
  speaker: {
    fontSize: 14,
    fontWeight: '600',
  },
  userPanel: {
    borderRadius: Radius,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
  },
  body: {
    fontSize: 17,
    lineHeight: 26,
  },
  inlineAction: {
    marginTop: Spacing.two,
  },
  notice: {
    gap: Spacing.two,
    padding: Spacing.three,
    borderRadius: Radius,
  },
  composer: {
    gap: Spacing.two,
    padding: Spacing.three,
    borderTopWidth: 1,
  },
  input: {
    minHeight: 56,
    maxHeight: 156,
    borderWidth: 1,
    borderRadius: Radius,
    paddingHorizontal: Spacing.three,
    paddingVertical: Spacing.two,
    fontSize: 17,
    lineHeight: 26,
    textAlignVertical: 'top',
  },
  sendRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two,
  },
});
