// Yüksek riskli işlem için onay kartı. Yazı kutusunun hemen üstüne sabitlenir.
// Açıklama metni sunucudaki koddan gelir (LLM yazmaz). Kalan süre çubukla gösterilir;
// süre dolarsa işlem yapılmaz.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';

import { renk, riskBilgisi, yaricap } from '../tema';

export default function OnayKarti({ onay, bekliyor, onKarar }) {
  const risk = riskBilgisi[onay.risk] || riskBilgisi.YUKSEK;
  const [kalan, setKalan] = useState(onay.expires_in);
  const [toplam] = useState(Math.max(onay.expires_in, 1));
  const [ayrinti, setAyrinti] = useState(false);

  // Sunucudan her sorguda güncel süre gelir; arada saniye saniye geri say.
  useEffect(() => setKalan(onay.expires_in), [onay.expires_in]);
  useEffect(() => {
    const t = setInterval(() => setKalan((k) => Math.max(0, k - 1)), 1000);
    return () => clearInterval(t);
  }, []);

  return (
    <View style={styles.kart}>
      <View style={styles.ust}>
        <Ionicons name="hand-left" size={18} color={renk.amber} />
        <Text style={styles.baslik}>Onayın gerekiyor</Text>
        <Text style={[styles.risk, { color: risk.renk }]}>{risk.etiket} risk</Text>
      </View>

      <Text style={styles.aciklama}>{onay.description}</Text>

      <Pressable onPress={() => setAyrinti(!ayrinti)} hitSlop={6}>
        <Text style={styles.ayrintiDugme}>{ayrinti ? 'Ayrıntıyı gizle' : 'Ayrıntıyı göster'}</Text>
      </Pressable>
      {ayrinti && (
        <Text style={styles.kod}>
          {onay.tool}
          {'\n'}
          {JSON.stringify(onay.params, null, 2)}
        </Text>
      )}

      <View style={styles.sureCubugu}>
        <View style={[styles.sureDolu, { width: `${(kalan / toplam) * 100}%` }]} />
      </View>
      <Text style={styles.sure}>{kalan > 0 ? `${kalan} sn içinde karar ver` : 'Süre doldu, işlem yapılmayacak'}</Text>

      {bekliyor ? (
        <ActivityIndicator color={renk.amber} style={styles.yukleniyor} />
      ) : (
        <View style={styles.butonlar}>
          <Pressable style={({ pressed }) => [styles.buton, styles.reddet, pressed && styles.basili]} onPress={() => onKarar(false)}>
            <Text style={styles.reddetYazi}>Reddet</Text>
          </Pressable>
          <Pressable
            style={({ pressed }) => [styles.buton, styles.onayla, pressed && styles.basili]}
            onPress={() => onKarar(true)}
            disabled={kalan <= 0}
          >
            <Text style={styles.onaylaYazi}>Onayla</Text>
          </Pressable>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  kart: {
    marginHorizontal: 12,
    marginTop: 10,
    backgroundColor: renk.amberSoluk,
    borderRadius: yaricap.orta,
    borderWidth: 1,
    borderColor: '#EBCB8B',
    padding: 14,
    gap: 6,
  },
  ust: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  baslik: { fontSize: 15, fontWeight: '700', color: renk.murekkep, flex: 1 },
  risk: { fontSize: 13, fontWeight: '600' },
  aciklama: { fontSize: 16, lineHeight: 22, color: renk.murekkep },
  ayrintiDugme: { fontSize: 13, color: renk.amber, fontWeight: '600' },
  kod: { fontFamily: 'monospace', fontSize: 12, color: renk.murekkep, backgroundColor: '#FFFFFFAA', padding: 8, borderRadius: 6 },
  sureCubugu: { height: 4, backgroundColor: '#EED9B4', borderRadius: 2, overflow: 'hidden', marginTop: 4 },
  sureDolu: { height: 4, backgroundColor: renk.amber },
  sure: { fontSize: 12, color: renk.soluk },
  yukleniyor: { marginTop: 8 },
  butonlar: { flexDirection: 'row', gap: 10, marginTop: 6 },
  buton: { flex: 1, paddingVertical: 12, borderRadius: yaricap.kucuk + 2, alignItems: 'center', borderBottomWidth: 3 },
  basili: { borderBottomWidth: 1, marginTop: 2 },
  reddet: { backgroundColor: renk.yuzey, borderWidth: 1, borderColor: renk.cizgi, borderBottomColor: renk.tusKenar },
  onayla: { backgroundColor: renk.amber, borderBottomColor: '#93600B' },
  reddetYazi: { color: renk.murekkep, fontWeight: '700', fontSize: 16 },
  onaylaYazi: { color: '#fff', fontWeight: '700', fontSize: 16 },
});
