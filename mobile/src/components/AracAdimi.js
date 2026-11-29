// "Yapılanlar" fişindeki tek satır: önce ne olduğu (özet), altında küçük harfle hangi araç.
import { StyleSheet, Text, View } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';

import { renk } from '../tema';

const durum = {
  running: { ikon: 'ellipsis-horizontal-circle', renk: renk.soluk, metin: 'Çalışıyor' },
  waiting_approval: { ikon: 'hand-left', renk: renk.amber, metin: 'Onay bekliyor' },
  done: { ikon: 'checkmark-circle', renk: renk.yesil, metin: 'Tamamlandı' },
  error: { ikon: 'close-circle', renk: renk.kirmizi, metin: 'Yapılamadı' },
  rejected: { ikon: 'remove-circle', renk: renk.kirmizi, metin: 'Yapılmadı' },
};

export default function AracAdimi({ adim }) {
  const d = durum[adim.status] || durum.running;
  return (
    <View style={styles.satir}>
      <Ionicons name={d.ikon} size={18} color={d.renk} style={styles.ikon} />
      <View style={styles.metinler}>
        <Text style={styles.ozet} numberOfLines={2}>
          {adim.summary || d.metin}
        </Text>
        <Text style={styles.arac}>{adim.tool}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  satir: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  ikon: { marginTop: 1 },
  metinler: { flex: 1 },
  ozet: { fontSize: 14, color: renk.murekkep, fontWeight: '500' },
  arac: { fontSize: 12, color: renk.soluk, marginTop: 1 },
});
