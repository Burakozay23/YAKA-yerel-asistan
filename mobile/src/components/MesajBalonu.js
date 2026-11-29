// Sohbetteki tek bir mesaj.
// - Kullanıcı: sağda kobalt balon.
// - Ajan: balonsuz, solda ince bir çizgiyle; üstünde "yapılanlar" fişi (hangi işlem, sonucu ne).
// - Hata: kırmızı çizgi ve kısa açıklama.
import { StyleSheet, Text, View } from 'react-native';

import AracAdimi from './AracAdimi';
import { renk, yaricap } from '../tema';

function saat(zaman) {
  const d = new Date(zaman);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

export default function MesajBalonu({ mesaj }) {
  if (mesaj.tur === 'kullanici') {
    return (
      <View style={styles.sagSatir}>
        <View style={styles.kullaniciBalon}>
          <Text style={styles.kullaniciYazi}>{mesaj.metin}</Text>
        </View>
        <Text style={styles.saat}>{saat(mesaj.zaman)}</Text>
      </View>
    );
  }

  const hata = mesaj.tur === 'hata';
  return (
    <View style={[styles.ajan, hata && styles.ajanHata]}>
      {mesaj.adimlar?.length > 0 && (
        <View style={styles.fis}>
          {mesaj.adimlar.map((adim, i) => (
            <AracAdimi key={`${adim.tool}-${i}`} adim={adim} />
          ))}
        </View>
      )}
      <Text style={[styles.ajanYazi, hata && styles.hataYazi]}>{mesaj.metin}</Text>
      <Text style={styles.saatSol}>{saat(mesaj.zaman)}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  sagSatir: { alignItems: 'flex-end', marginVertical: 6 },
  kullaniciBalon: {
    maxWidth: '82%',
    backgroundColor: renk.kobalt,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: yaricap.buyuk,
    borderBottomRightRadius: 6,
  },
  kullaniciYazi: { color: '#fff', fontSize: 16, lineHeight: 22 },
  saat: { fontSize: 11, color: renk.soluk, marginTop: 3, marginRight: 4 },

  ajan: {
    marginVertical: 8,
    marginRight: 24,
    paddingLeft: 12,
    borderLeftWidth: 3,
    borderLeftColor: renk.cizgi,
    gap: 8,
  },
  ajanHata: { borderLeftColor: renk.kirmizi },
  fis: {
    backgroundColor: renk.yuzey,
    borderRadius: yaricap.orta,
    borderWidth: 1,
    borderColor: renk.cizgi,
    paddingVertical: 8,
    paddingHorizontal: 10,
    gap: 6,
  },
  ajanYazi: { fontSize: 16, lineHeight: 23, color: renk.murekkep },
  hataYazi: { color: renk.kirmizi },
  saatSol: { fontSize: 11, color: renk.soluk },
});
