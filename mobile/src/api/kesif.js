// Bilgisayarı (backend'i) otomatik bulma.
//
// Fikir: Uygulama Expo Go'da çalışırken kodunu zaten bilgisayardaki Expo sunucusundan
// (Metro, port 8081) indiriyor. Yani telefon bilgisayarın IP adresini biliyor. Backend de
// aynı bilgisayarda 8000 portunda çalıştığı için adresi buradan türetebiliriz.
// Ağ değişip bilgisayarın IP'si değişse bile, QR'ı okutunca Expo yeni IP'yi verir.
//
// Sıra: (1) Expo'nun verdiği IP + 8000, (2) son başarılı adres. İkisi de olmazsa kullanıcı
// adresi elle yazar.
import Constants from 'expo-constants';

import { baglantiTest } from './client';

export const VARSAYILAN_PORT = 8000;

export function expoBilgisayarIp() {
  const hostUri =
    Constants.expoConfig?.hostUri ||
    Constants.expoGoConfig?.debuggerHost ||
    Constants.manifest2?.extra?.expoGo?.debuggerHost ||
    '';
  const host = hostUri.split(':')[0];
  // Tünel modunda (exp.direct gibi) adres bir alan adıdır; backend oradan erişilemez.
  if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(host) || host.startsWith('127.')) return '';
  return host;
}

// Adayları sırayla dener; bu projenin sunucusu olduğu doğrulanan ilk adresi döner.
export async function bilgisayariBul(sonAdres) {
  const adaylar = [];
  const ip = expoBilgisayarIp();
  if (ip) adaylar.push(`http://${ip}:${VARSAYILAN_PORT}`);
  if (sonAdres && !adaylar.includes(sonAdres)) adaylar.push(sonAdres);

  for (const adres of adaylar) {
    try {
      const cevap = await baglantiTest(adres);
      if (cevap?.status === 'ok' && (!cevap.uygulama || cevap.uygulama === 'yerel-ai-ajan')) {
        return adres;
      }
    } catch {
      // sıradaki adayı dene
    }
  }
  return '';
}
