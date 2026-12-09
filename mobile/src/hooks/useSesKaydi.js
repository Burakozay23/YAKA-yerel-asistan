// Ses kaydı (dokun başlat / dokun bitir) ve bilgisayarda yazıya çevirme.
// Metin otomatik gönderilmez, yazı kutusuna konur.
import { useEffect, useRef, useState } from 'react';
import {
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';

// 16 kHz mono: Whisper'ın girdisiyle aynı, dosya küçük kalır.
const KAYIT_AYARI = {
  ...RecordingPresets.HIGH_QUALITY,
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 48000,
};

export default function useSesKaydi({ api, enFazlaSn = 30, onMetin, onHata }) {
  const kayitci = useAudioRecorder(KAYIT_AYARI);
  const kayitDurumu = useAudioRecorderState(kayitci, 250);
  const [asama, setAsamaState] = useState('bos'); // bos | hazirlaniyor | kayit | cevriliyor
  const asamaRef = useRef('bos');
  const acik = useRef(true);

  function setAsama(yeni) {
    asamaRef.current = yeni;
    if (acik.current) setAsamaState(yeni);
  }

  async function baslat() {
    if (asamaRef.current !== 'bos') return;
    setAsama('hazirlaniyor');
    try {
      const izin = await requestRecordingPermissionsAsync();
      if (!izin.granted) {
        setAsama('bos');
        onHata('Mikrofon izni verilmedi. Telefon ayarlarından Expo Go için mikrofon iznini açabilirsin.');
        return;
      }
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await kayitci.prepareToRecordAsync();
      kayitci.record();
      setAsama('kayit');
    } catch (e) {
      setAsama('bos');
      onHata('Kayıt başlatılamadı. Mikrofonu başka bir uygulama kullanıyor olabilir.');
    }
  }

  async function bitir(iptal = false) {
    if (asamaRef.current !== 'kayit') return;
    setAsama(iptal ? 'bos' : 'cevriliyor');
    let uri = null;
    try {
      await kayitci.stop();
      uri = kayitci.uri;
    } catch {
      uri = null;
    }
    setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }).catch(() => {});
    if (iptal) return;
    if (!uri) {
      setAsama('bos');
      onHata('Kayıt alınamadı, tekrar dene.');
      return;
    }
    try {
      const sonuc = await api.sesiYaziyaCevir(uri);
      if (acik.current) onMetin(sonuc.metin);
    } catch (e) {
      if (acik.current) onHata(e.message);
    } finally {
      setAsama('bos');
    }
  }

  useEffect(() => {
    if (asamaRef.current === 'kayit' && kayitDurumu.durationMillis >= enFazlaSn * 1000) {
      bitir(false);
    }
  }, [kayitDurumu.durationMillis, enFazlaSn]);

  // Ekrandan çıkılırsa mikrofon açık kalmasın.
  useEffect(() => {
    acik.current = true;
    return () => {
      acik.current = false;
      if (asamaRef.current === 'kayit') {
        try {
          kayitci.stop().catch(() => {});
        } catch {
          // kaydedici zaten serbest bırakılmış olabilir
        }
      }
    };
  }, [kayitci]);

  return {
    asama,
    sureSn: Math.floor((kayitDurumu.durationMillis || 0) / 1000),
    baslat,
    bitir: () => bitir(false),
    iptal: () => bitir(true),
  };
}
