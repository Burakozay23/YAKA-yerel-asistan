// Sohbet: mesaj bir görev başlatır ve görev bitene kadar durumu yoklanır; onay gerekirse
// onay kartı açılır. Yazı kutusu boşken gönder tuşu mikrofona dönüşür.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  FlatList,
  Keyboard,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useHeaderHeight } from '@react-navigation/elements';
import { useFocusEffect } from '@react-navigation/native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';

import DurumGostergesi from '../components/DurumGostergesi';
import HizliTuslar from '../components/HizliTuslar';
import KlavyeAlani from '../components/KlavyeAlani';
import MesajBalonu from '../components/MesajBalonu';
import OnayKarti from '../components/OnayKarti';
import useSesKaydi from '../hooks/useSesKaydi';
import { kullanimKaydet, kullanimYukle } from '../storage/oturum';
import { renk, yaricap } from '../tema';

const SORGU_ARALIGI = 1000; // ms
const EN_FAZLA_AG_HATASI = 5;

// Sohbetin başındaki karşılama mesajı. Telefonda üretilir; modele gönderilmez, beklemeye yol açmaz.
const karsilamaMesaji = () => ({ id: 'karsilama', tur: 'ajan', karsilama: true, zaman: Date.now() });

function karsilamaMetni(sesVar) {
  return (
    'Merhaba, ben YAKA. Bilgisayarını telefondan kontrol etmene yardım eden yerel asistanınım; ' +
    'her şey kendi bilgisayarında çalışıyor.\n\n' +
    (sesVar
      ? 'Ne yapmamı istersin? Yazabilir, mikrofona dokunup söyleyebilir ya da aşağıdaki tuşlardan birini seçebilirsin. '
      : 'Ne yapmamı istersin? Yazabilir ya da aşağıdaki tuşlardan birini seçebilirsin. ') +
    'Riskli bir işlem yapmadan önce sana sorarım.'
  );
}

function titret(tur) {
  if (Platform.OS === 'web') return;
  Haptics.notificationAsync(tur).catch(() => {});
}

export default function SohbetEkrani({ navigation, api }) {
  const [mesajlar, setMesajlar] = useState(() => [karsilamaMesaji()]);
  const [metin, setMetin] = useState('');
  const [gorev, setGorev] = useState(null); // sunucudaki aktif görevin son hali
  const [kararGonderiliyor, setKararGonderiliyor] = useState(false);
  const [kartlar, setKartlar] = useState([]);
  const [kullanim, setKullanim] = useState({});
  const [durum, setDurum] = useState(null); // { hazir, model } | { hata }
  const [klavyeAcik, setKlavyeAcik] = useState(false);

  const listeRef = useRef(null);
  const girdiRef = useRef(null);
  const zamanlayici = useRef(null);
  const agHatasi = useRef(0);
  const ekranAcik = useRef(true);
  const sonOnayId = useRef(null);
  const ses = useSesKaydi({
    api,
    enFazlaSn: durum?.ses?.max_sn || 30,
    onMetin: (yazi) => setMetin((onceki) => (onceki.trim() ? `${onceki.trim()} ${yazi}` : yazi)),
    onHata: (hata) => mesajEkle({ tur: 'hata', metin: hata }),
  });
  const basligiYukseklik = useHeaderHeight();
  const kenar = useSafeAreaInsets();

  useEffect(() => {
    ekranAcik.current = true;
    const ac = Keyboard.addListener('keyboardDidShow', () => {
      setKlavyeAcik(true);
      setTimeout(() => listeRef.current?.scrollToEnd({ animated: true }), 50);
    });
    const kapa = Keyboard.addListener('keyboardDidHide', () => setKlavyeAcik(false));
    kullanimYukle().then(setKullanim);
    return () => {
      ekranAcik.current = false;
      clearTimeout(zamanlayici.current);
      ac.remove();
      kapa.remove();
    };
  }, []);

  // Ekrana her dönüldüğünde tuşları ve sunucu durumunu tazele.
  const tazele = useCallback(async () => {
    try {
      const k = await api.hizliEylemler();
      setKartlar(k.kartlar || []);
    } catch {
      // eski sunucu sürümü veya bağlantı yok: tuş şeridi gizli kalır
    }
    try {
      const d = await api.durum();
      setDurum({ hazir: d.ollama_hazir, model: d.model, ses: d.ses });
    } catch (e) {
      setDurum({ hata: e.message });
    }
  }, [api]);
  useFocusEffect(
    useCallback(() => {
      tazele();
    }, [tazele]),
  );

  useLayoutEffect(() => {
    navigation.setOptions({
      headerRight: () => (
        <View style={styles.baslikSag}>
          <Pressable onPress={() => navigation.navigate('Ayarlar')} style={styles.durumHap} hitSlop={6}>
            <View
              style={[
                styles.durumNokta,
                { backgroundColor: !durum ? renk.tusKenar : durum.hazir ? renk.yesil : renk.kirmizi },
              ]}
            />
            <Text style={styles.durumYazi} numberOfLines={1}>
              {!durum ? 'Bağlanıyor' : durum.hata ? 'Bağlantı yok' : durum.hazir ? durum.model : 'Model kapalı'}
            </Text>
          </Pressable>
          <Pressable onPress={yeniSohbet} hitSlop={8} accessibilityLabel="Yeni sohbet">
            <Ionicons name="create-outline" size={23} color={renk.murekkep} />
          </Pressable>
          <Pressable onPress={() => navigation.navigate('Ayarlar')} hitSlop={8} accessibilityLabel="Ayarlar">
            <Ionicons name="settings-outline" size={22} color={renk.murekkep} />
          </Pressable>
        </View>
      ),
    });
  });

  const siraliKartlar = useMemo(
    () =>
      kartlar
        .map((k, i) => ({ k, i }))
        .sort((a, b) => (kullanim[b.k.id] || 0) - (kullanim[a.k.id] || 0) || a.i - b.i)
        .map((x) => x.k),
    [kartlar, kullanim],
  );

  function tusSecildi(kart) {
    const yeni = { ...kullanim, [kart.id]: (kullanim[kart.id] || 0) + 1 };
    setKullanim(yeni);
    kullanimKaydet(yeni);
    if (kart.gonder) {
      gonder(kart.komut);
    } else {
      setMetin(kart.komut);
      setTimeout(() => girdiRef.current?.focus(), 50);
    }
  }

  function mesajEkle(mesaj) {
    setMesajlar((onceki) => [...onceki, { id: String(Date.now()) + Math.random(), zaman: Date.now(), ...mesaj }]);
  }

  async function yeniSohbet() {
    if (gorev) return; // görev sürerken sıfırlama yapılmaz
    try {
      await api.sohbetiSifirla();
    } catch {
      // sunucuya ulaşılamazsa ekranı yine de temizle
    }
    setMesajlar([karsilamaMesaji()]);
  }

  async function gonder(hazirMetin) {
    const yazi = (hazirMetin ?? metin).trim();
    if (!yazi || gorev) return;
    if (hazirMetin === undefined) setMetin('');
    mesajEkle({ tur: 'kullanici', metin: yazi });
    try {
      const yeniGorev = await api.mesajGonder(yazi);
      agHatasi.current = 0;
      setGorev(yeniGorev);
      zamanlayici.current = setTimeout(() => sorgula(yeniGorev.task_id), SORGU_ARALIGI);
    } catch (e) {
      mesajEkle({ tur: 'hata', metin: e.message });
    }
  }

  async function sorgula(gorevId) {
    if (!ekranAcik.current) return;
    try {
      const son = await api.gorev(gorevId);
      agHatasi.current = 0;
      if (!ekranAcik.current) return;

      if (son.status === 'completed') {
        mesajEkle({ tur: 'ajan', metin: son.answer || 'Tamamlandı.', adimlar: son.steps });
        setGorev(null);
        return;
      }
      if (son.status === 'failed') {
        mesajEkle({ tur: 'hata', metin: son.error || 'Görev tamamlanamadı.', adimlar: son.steps });
        titret(Haptics.NotificationFeedbackType.Error);
        setGorev(null);
        return;
      }
      if (son.pending_approval && son.pending_approval.approval_id !== sonOnayId.current) {
        sonOnayId.current = son.pending_approval.approval_id;
        Keyboard.dismiss();
        titret(Haptics.NotificationFeedbackType.Warning);
      }
      setGorev(son);
    } catch (e) {
      if (e.status === 401) return; // App.js giriş ekranına döndürür
      agHatasi.current += 1;
      if (agHatasi.current >= EN_FAZLA_AG_HATASI) {
        mesajEkle({ tur: 'hata', metin: 'Sunucuyla bağlantı koptu. ' + e.message });
        setGorev(null);
        return;
      }
    }
    zamanlayici.current = setTimeout(() => sorgula(gorevId), SORGU_ARALIGI);
  }

  async function kararVer(onayla) {
    if (!gorev?.pending_approval) return;
    setKararGonderiliyor(true);
    try {
      await api.kararVer(gorev.pending_approval.approval_id, onayla);
      setGorev({ ...gorev, pending_approval: null, phase: onayla ? 'Onaylandı, çalıştırılıyor…' : 'Reddedildi' });
    } catch (e) {
      mesajEkle({ tur: 'hata', metin: e.message });
    } finally {
      setKararGonderiliyor(false);
    }
  }

  const gonderilebilir = metin.trim().length > 0 && !gorev;
  const sesVar = !!durum?.ses?.acik;
  const sesModu = ses.asama !== 'bos';
  const mikrofonGoster = sesVar && (sesModu || metin.trim().length === 0);
  const tuslarGorunur = metin.trim().length === 0 && !sesModu;

  function mikrofonaBasildi() {
    if (ses.asama === 'kayit') {
      titret(Haptics.NotificationFeedbackType.Success);
      ses.bitir();
    } else if (ses.asama === 'bos') {
      Keyboard.dismiss();
      if (Platform.OS !== 'web') Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
      ses.baslat();
    }
  }
  const sureYazisi = (sn) => `${Math.floor(sn / 60)}:${String(sn % 60).padStart(2, '0')}`;

  return (
    <KlavyeAlani style={styles.kap} ustBosluk={basligiYukseklik}>
      <FlatList
        ref={listeRef}
        style={styles.liste}
        contentContainerStyle={styles.listeIcerik}
        data={mesajlar}
        keyExtractor={(item) => item.id}
        extraData={sesVar}
        renderItem={({ item }) => (
          <MesajBalonu mesaj={item.karsilama ? { ...item, metin: karsilamaMetni(sesVar) } : item} />
        )}
        onContentSizeChange={() => listeRef.current?.scrollToEnd({ animated: true })}
        keyboardShouldPersistTaps="handled"
        ListFooterComponent={gorev && !gorev.pending_approval ? <DurumGostergesi gorev={gorev} /> : null}
      />

      {gorev?.pending_approval && (
        <OnayKarti
          key={gorev.pending_approval.approval_id}
          onay={gorev.pending_approval}
          bekliyor={kararGonderiliyor}
          onKarar={kararVer}
        />
      )}

      <View style={[styles.alt, { paddingBottom: klavyeAcik ? 8 : Math.max(kenar.bottom, 8) }]}>
        {tuslarGorunur && !gorev?.pending_approval && (
          <HizliTuslar kartlar={siraliKartlar} pasif={!!gorev} onSec={tusSecildi} />
        )}
        <View style={styles.yazmaSatiri}>
          {sesModu ? (
            <View style={styles.kayitCubugu} accessibilityLiveRegion="polite">
              {ses.asama === 'cevriliyor' || ses.asama === 'hazirlaniyor' ? (
                <>
                  <ActivityIndicator size="small" color={renk.kobalt} />
                  <Text style={styles.kayitYazi}>
                    {ses.asama === 'cevriliyor' ? 'Yazıya çevriliyor…' : 'Mikrofon açılıyor…'}
                  </Text>
                </>
              ) : (
                <>
                  <View style={styles.kayitNokta} />
                  <Text style={styles.kayitYazi}>
                    Dinliyorum{'  '}
                    <Text style={styles.kayitSure}>
                      {sureYazisi(ses.sureSn)} / {sureYazisi(durum?.ses?.max_sn || 30)}
                    </Text>
                  </Text>
                  <Pressable onPress={ses.iptal} hitSlop={10} style={styles.iptal} accessibilityLabel="Kaydı iptal et">
                    <Text style={styles.iptalYazi}>İptal</Text>
                  </Pressable>
                </>
              )}
            </View>
          ) : (
            <TextInput
              ref={girdiRef}
              style={styles.girdi}
              value={metin}
              onChangeText={setMetin}
              placeholder={gorev ? 'YAKA çalışıyor…' : sesVar ? 'Yaz ya da mikrofona dokun' : 'Bilgisayarına bir şey söyle'}
              placeholderTextColor={renk.soluk}
              editable={!gorev}
              multiline
              maxLength={2000}
            />
          )}
          {mikrofonGoster ? (
            <Pressable
              style={({ pressed }) => [
                styles.gonder,
                ses.asama === 'kayit' && styles.kayitTusu,
                (gorev || ses.asama === 'cevriliyor' || ses.asama === 'hazirlaniyor') && styles.gonderPasif,
                pressed && styles.gonderBasili,
              ]}
              onPress={mikrofonaBasildi}
              disabled={!!gorev || ses.asama === 'cevriliyor' || ses.asama === 'hazirlaniyor'}
              accessibilityLabel={ses.asama === 'kayit' ? 'Kaydı bitir' : 'Sesli komut ver'}
            >
              <Ionicons name={ses.asama === 'kayit' ? 'stop' : 'mic'} size={22} color="#fff" />
            </Pressable>
          ) : (
            <Pressable
              style={({ pressed }) => [styles.gonder, !gonderilebilir && styles.gonderPasif, pressed && styles.gonderBasili]}
              onPress={() => gonder()}
              disabled={!gonderilebilir}
              accessibilityLabel="Gönder"
            >
              <Ionicons name="arrow-up" size={22} color="#fff" />
            </Pressable>
          )}
        </View>
      </View>
    </KlavyeAlani>
  );
}

const styles = StyleSheet.create({
  kap: { flex: 1, backgroundColor: renk.zemin },
  liste: { flex: 1 },
  // Mesajlar alttan, yazı kutusunun yanından başlar.
  listeIcerik: { flexGrow: 1, justifyContent: 'flex-end', paddingHorizontal: 16, paddingTop: 12, paddingBottom: 12 },

  baslikSag: { flexDirection: 'row', alignItems: 'center', gap: 16, marginRight: 4 },
  durumHap: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: renk.yuzey,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: 14,
    paddingHorizontal: 10,
    paddingVertical: 4,
    maxWidth: 140,
  },
  durumNokta: { width: 8, height: 8, borderRadius: 4 },
  durumYazi: { fontSize: 12.5, color: renk.murekkep, fontWeight: '500', flexShrink: 1 },

  alt: { backgroundColor: renk.zemin, borderTopWidth: 1, borderTopColor: renk.cizgi },
  yazmaSatiri: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, paddingHorizontal: 12, paddingTop: 10 },
  girdi: {
    flex: 1,
    minHeight: 46,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: yaricap.buyuk + 3,
    paddingHorizontal: 16,
    paddingTop: 12,
    paddingBottom: 12,
    fontSize: 16,
    color: renk.murekkep,
    backgroundColor: renk.yuzey,
  },
  gonder: {
    width: 46,
    height: 46,
    borderRadius: 23,
    backgroundColor: renk.kobalt,
    alignItems: 'center',
    justifyContent: 'center',
    borderBottomWidth: 3,
    borderBottomColor: renk.kobaltKoyu,
  },
  gonderBasili: { borderBottomWidth: 1, marginTop: 2 },
  kayitTusu: { backgroundColor: renk.kirmizi, borderBottomColor: '#9C2A22' },
  kayitCubugu: {
    flex: 1,
    minHeight: 46,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: yaricap.buyuk + 3,
    paddingHorizontal: 16,
    backgroundColor: renk.yuzey,
  },
  kayitNokta: { width: 10, height: 10, borderRadius: 5, backgroundColor: renk.kirmizi },
  kayitYazi: { flex: 1, fontSize: 15, color: renk.murekkep },
  kayitSure: { color: renk.soluk, fontVariant: ['tabular-nums'] },
  iptal: { paddingVertical: 6, paddingHorizontal: 4 },
  iptalYazi: { fontSize: 15, color: renk.kobalt, fontWeight: '600' },
  gonderPasif: { backgroundColor: renk.tusKenar, borderBottomColor: renk.tusKenar },
});
