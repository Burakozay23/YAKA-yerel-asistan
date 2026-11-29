// Giriş ekranı.
// Açılışta bilgisayar (backend) otomatik aranır; bulunursa sadece şifre sorulur.
// Bulunamazsa adres elle yazılabilir. Şifre her açılışta sorulur.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';

import { baglantiTest, girisYap, sunucuAdresiDuzelt } from '../api/client';
import { bilgisayariBul } from '../api/kesif';
import KlavyeAlani from '../components/KlavyeAlani';
import { renk, yaricap } from '../tema';

export default function GirisEkrani({ sonSunucu, mesaj, onGiris }) {
  const [sunucu, setSunucu] = useState(sonSunucu || '');
  const [arama, setArama] = useState('araniyor'); // araniyor | bulundu | bulunamadi
  const [elle, setElle] = useState(false);
  const [sifre, setSifre] = useState('');
  const [gizli, setGizli] = useState(true);
  const [bekliyor, setBekliyor] = useState(false);
  const [hata, setHata] = useState('');
  const [bilgi, setBilgi] = useState(mesaj || '');

  const ara = useCallback(async () => {
    setArama('araniyor');
    setHata('');
    const bulunan = await bilgisayariBul(sonSunucu);
    if (bulunan) {
      setSunucu(bulunan);
      setArama('bulundu');
      setElle(false);
    } else {
      setArama('bulunamadi');
      setElle(true);
    }
  }, [sonSunucu]);

  useEffect(() => {
    ara();
  }, [ara]);

  async function elleBaglan() {
    const adres = sunucuAdresiDuzelt(sunucu);
    if (!adres) {
      setHata('Bilgisayarın adresini yaz.');
      return;
    }
    setBekliyor(true);
    setHata('');
    try {
      await baglantiTest(adres);
      setSunucu(adres);
      setArama('bulundu');
      setElle(false);
    } catch (e) {
      setHata(e.message);
    } finally {
      setBekliyor(false);
    }
  }

  async function giris() {
    const adres = sunucuAdresiDuzelt(sunucu);
    if (!adres) {
      setHata('Önce bilgisayarın adresini yaz.');
      setElle(true);
      return;
    }
    if (!sifre) {
      setHata('Şifreni yaz.');
      return;
    }
    setBekliyor(true);
    setHata('');
    setBilgi('');
    try {
      const cevap = await girisYap(adres, sifre);
      setSifre('');
      await onGiris(adres, cevap.token);
    } catch (e) {
      setHata(e.message);
      setBekliyor(false);
    }
  }

  const gorunenAdres = sunucu.replace(/^https?:\/\//, '');

  return (
    <SafeAreaView style={styles.kap}>
      <KlavyeAlani style={styles.kap}>
        <ScrollView contentContainerStyle={styles.icerik} keyboardShouldPersistTaps="handled">
          <View style={styles.logo}>
            <Ionicons name="desktop-outline" size={28} color={renk.kobalt} />
          </View>
          <Text style={styles.baslik}>Yerel Ajan</Text>
          <Text style={styles.altBaslik}>Bilgisayarına telefondan komut ver. Her şey kendi bilgisayarında çalışır.</Text>

          {bilgi !== '' && <Text style={styles.bilgi}>{bilgi}</Text>}

          {/* Bilgisayar bağlantısı */}
          <View style={styles.baglanti}>
            {arama === 'araniyor' ? (
              <ActivityIndicator size="small" color={renk.kobalt} />
            ) : (
              <View style={[styles.nokta, { backgroundColor: arama === 'bulundu' ? renk.yesil : renk.kirmizi }]} />
            )}
            <View style={styles.esnek}>
              <Text style={styles.baglantiBaslik}>
                {arama === 'araniyor'
                  ? 'Bilgisayar aranıyor…'
                  : arama === 'bulundu'
                    ? 'Bilgisayar bulundu'
                    : 'Bilgisayar otomatik bulunamadı'}
              </Text>
              {arama === 'bulundu' && <Text style={styles.baglantiAlt}>{gorunenAdres}</Text>}
              {arama === 'bulunamadi' && (
                <Text style={styles.baglantiAlt}>Sunucu açık mı? Adresi aşağıya yazabilirsin.</Text>
              )}
            </View>
            {arama !== 'araniyor' && (
              <Pressable onPress={arama === 'bulundu' ? () => setElle(!elle) : ara} hitSlop={8}>
                <Text style={styles.baglantiDugme}>{arama === 'bulundu' ? (elle ? 'Kapat' : 'Değiştir') : 'Tekrar ara'}</Text>
              </Pressable>
            )}
          </View>

          {elle && (
            <View style={styles.elleAlan}>
              <Text style={styles.etiket}>Bilgisayarın adresi</Text>
              <View style={styles.satir}>
                <TextInput
                  style={[styles.girdi, styles.esnek, styles.adresGirdi]}
                  value={gorunenAdres}
                  onChangeText={setSunucu}
                  placeholder="192.168.43.120:8000"
                  placeholderTextColor={renk.soluk}
                  autoCapitalize="none"
                  autoCorrect={false}
                  keyboardType="url"
                />
                <Pressable style={({ pressed }) => [styles.kucukButon, pressed && styles.basiliKucuk]} onPress={elleBaglan} disabled={bekliyor}>
                  <Text style={styles.kucukButonYazi}>Bağlan</Text>
                </Pressable>
              </View>
              <Text style={styles.ipucu}>Adres, bilgisayarda sunucu açılınca terminalde yazar.</Text>
            </View>
          )}

          <Text style={[styles.etiket, styles.sifreEtiket]}>Erişim şifresi</Text>
          <View style={styles.sifreKutu}>
            <TextInput
              style={styles.sifreGirdi}
              value={sifre}
              onChangeText={setSifre}
              placeholder="Şifre"
              placeholderTextColor={renk.soluk}
              secureTextEntry={gizli}
              autoCapitalize="none"
              autoCorrect={false}
              onSubmitEditing={giris}
              returnKeyType="go"
            />
            <Pressable onPress={() => setGizli(!gizli)} hitSlop={8} accessibilityLabel={gizli ? 'Şifreyi göster' : 'Şifreyi gizle'}>
              <Ionicons name={gizli ? 'eye-outline' : 'eye-off-outline'} size={22} color={renk.soluk} />
            </Pressable>
          </View>

          {hata !== '' && <Text style={styles.hata}>{hata}</Text>}

          <Pressable
            style={({ pressed }) => [styles.buton, pressed && styles.basili, bekliyor && styles.pasif]}
            onPress={giris}
            disabled={bekliyor}
          >
            {bekliyor ? <ActivityIndicator color="#fff" /> : <Text style={styles.butonYazi}>Giriş yap</Text>}
          </Pressable>
        </ScrollView>
      </KlavyeAlani>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  kap: { flex: 1, backgroundColor: renk.zemin },
  icerik: { flexGrow: 1, justifyContent: 'center', padding: 24 },
  logo: {
    width: 56,
    height: 56,
    borderRadius: yaricap.orta,
    backgroundColor: renk.yuzey,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderBottomWidth: 4,
    borderBottomColor: renk.tusKenar,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
  },
  baslik: { fontSize: 34, lineHeight: 40, fontWeight: '700', color: renk.murekkep, letterSpacing: -0.6 },
  altBaslik: { fontSize: 15.5, lineHeight: 22, color: renk.soluk, marginTop: 6, maxWidth: 320 },
  bilgi: { color: renk.amber, marginTop: 16, fontSize: 14, lineHeight: 20 },

  baglanti: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginTop: 28,
    padding: 14,
    backgroundColor: renk.yuzey,
    borderRadius: yaricap.orta,
    borderWidth: 1,
    borderColor: renk.cizgi,
  },
  nokta: { width: 10, height: 10, borderRadius: 5 },
  esnek: { flex: 1 },
  baglantiBaslik: { fontSize: 15, fontWeight: '600', color: renk.murekkep },
  baglantiAlt: { fontSize: 13, color: renk.soluk, marginTop: 2 },
  baglantiDugme: { fontSize: 14, fontWeight: '600', color: renk.kobalt },

  elleAlan: { marginTop: 14 },
  satir: { flexDirection: 'row', gap: 8 },
  etiket: { fontSize: 14, fontWeight: '600', color: renk.murekkep, marginBottom: 6 },
  sifreEtiket: { marginTop: 22 },
  girdi: {
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: yaricap.orta,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 16,
    color: renk.murekkep,
    backgroundColor: renk.yuzey,
  },
  adresGirdi: { minWidth: 0 },
  kucukButon: {
    flexShrink: 0,
    justifyContent: 'center',
    paddingHorizontal: 16,
    borderRadius: yaricap.orta,
    backgroundColor: renk.yuzey,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderBottomWidth: 3,
    borderBottomColor: renk.tusKenar,
  },
  basiliKucuk: { borderBottomWidth: 1, marginTop: 2 },
  kucukButonYazi: { color: renk.kobalt, fontWeight: '700', fontSize: 15 },
  ipucu: { fontSize: 13, color: renk.soluk, marginTop: 6 },
  sifreKutu: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: yaricap.orta,
    paddingHorizontal: 14,
    backgroundColor: renk.yuzey,
  },
  sifreGirdi: { flex: 1, paddingVertical: 13, fontSize: 16, color: renk.murekkep },
  hata: { color: renk.kirmizi, marginTop: 12, fontSize: 14, lineHeight: 20 },
  buton: {
    backgroundColor: renk.kobalt,
    paddingVertical: 15,
    borderRadius: yaricap.orta,
    alignItems: 'center',
    marginTop: 24,
    borderBottomWidth: 4,
    borderBottomColor: renk.kobaltKoyu,
  },
  basili: { borderBottomWidth: 2, marginTop: 26 },
  pasif: { opacity: 0.6 },
  butonYazi: { color: '#fff', fontSize: 17, fontWeight: '700' },
});
