// Görev sürerken ajan satırında görünen gösterge: üç nokta + ne yaptığı + o ana kadarki adımlar.
import { useEffect, useRef } from 'react';
import { Animated, Easing, StyleSheet, Text, View } from 'react-native';

import AracAdimi from './AracAdimi';
import { renk } from '../tema';

function Noktalar() {
  const degerler = [useRef(new Animated.Value(0.3)).current, useRef(new Animated.Value(0.3)).current, useRef(new Animated.Value(0.3)).current];

  useEffect(() => {
    const animasyonlar = degerler.map((d, i) =>
      Animated.loop(
        Animated.sequence([
          Animated.delay(i * 160),
          Animated.timing(d, { toValue: 1, duration: 320, easing: Easing.out(Easing.quad), useNativeDriver: true }),
          Animated.timing(d, { toValue: 0.3, duration: 320, easing: Easing.in(Easing.quad), useNativeDriver: true }),
          Animated.delay((2 - i) * 160),
        ]),
      ),
    );
    animasyonlar.forEach((a) => a.start());
    return () => animasyonlar.forEach((a) => a.stop());
  }, []);

  return (
    <View style={styles.noktalar}>
      {degerler.map((d, i) => (
        <Animated.View key={i} style={[styles.nokta, { opacity: d }]} />
      ))}
    </View>
  );
}

export default function DurumGostergesi({ gorev }) {
  return (
    <View style={styles.kap}>
      <View style={styles.satir}>
        <Noktalar />
        <Text style={styles.yazi}>{gorev.phase || 'Çalışıyor…'}</Text>
      </View>
      {gorev.steps?.length > 0 && (
        <View style={styles.adimlar}>
          {gorev.steps.map((adim, i) => (
            <AracAdimi key={`${adim.tool}-${i}`} adim={adim} />
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  kap: { marginVertical: 8, marginRight: 24, paddingLeft: 12, borderLeftWidth: 3, borderLeftColor: renk.kobalt, gap: 8 },
  satir: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  noktalar: { flexDirection: 'row', gap: 4 },
  nokta: { width: 7, height: 7, borderRadius: 4, backgroundColor: renk.kobalt },
  yazi: { fontSize: 15, color: renk.soluk },
  adimlar: { gap: 6 },
});
