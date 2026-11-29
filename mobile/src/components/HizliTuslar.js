// Sohbet ekranının altındaki kaydırmalı hızlı eylem "tuşları".
// Klavye tuşu gibi: alt kenarı kalın, basınca 2 px çöker.
// Kartlar sunucudaki config/quick_actions.yaml'dan gelir; sık kullanılanlar öne alınır.
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import Ikon from './Ikon';
import { renk, yaricap } from '../tema';

export default function HizliTuslar({ kartlar, pasif, onSec }) {
  if (!kartlar?.length) return null;

  return (
    <ScrollView
      horizontal
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.serit}
      keyboardShouldPersistTaps="handled"
    >
      {kartlar.map((kart) => (
        <Pressable
          key={kart.id}
          onPress={() => onSec(kart)}
          disabled={pasif}
          accessibilityRole="button"
          accessibilityLabel={kart.etiket}
          style={({ pressed }) => [styles.tus, pressed && styles.basili, pasif && styles.pasif]}
        >
          <Ikon ad={kart.ikon} boyut={22} renk={renk.kobalt} />
          <Text style={styles.etiket} numberOfLines={2}>
            {kart.etiket}
          </Text>
          {!kart.gonder && <View style={styles.yazNokta} />}
        </Pressable>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  serit: { paddingHorizontal: 12, paddingTop: 10, paddingBottom: 4, gap: 8 },
  tus: {
    width: 78,
    height: 74,
    borderRadius: yaricap.orta,
    backgroundColor: renk.yuzey,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderBottomWidth: 4,
    borderBottomColor: renk.tusKenar,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 4,
    gap: 4,
  },
  basili: { borderBottomWidth: 2, marginTop: 2, backgroundColor: renk.kobaltSoluk },
  pasif: { opacity: 0.45 },
  etiket: { fontSize: 11.5, lineHeight: 14, color: renk.murekkep, textAlign: 'center', fontWeight: '500' },
  // Bu tuş komutu hemen göndermez, yazı kutusuna yazar: köşede küçük bir nokta
  yazNokta: {
    position: 'absolute',
    top: 6,
    right: 6,
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: renk.tusKenar,
  },
});
