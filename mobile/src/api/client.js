// Backend istemcisi: token, zaman aşımı, 401 yönlendirmesi ve Türkçe hata mesajları.

import { Platform } from 'react-native';

const VARSAYILAN_ZAMAN_ASIMI = 10000; // ms

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status; // 0 = ağ hatası / zaman aşımı
  }
}

// "192.168.1.5:8000" gibi yazılan adresi "http://192.168.1.5:8000" biçimine getirir.
export function sunucuAdresiDuzelt(metin) {
  let adres = (metin || '').trim();
  if (!adres) return '';
  if (!/^https?:\/\//i.test(adres)) adres = 'http://' + adres;
  return adres.replace(/\/+$/, '');
}

async function istek(sunucu, yol, { method = 'GET', body, form, token, zamanAsimi } = {}) {
  const controller = new AbortController();
  const zamanlayici = setTimeout(() => controller.abort(), zamanAsimi ?? VARSAYILAN_ZAMAN_ASIMI);

  const headers = { Accept: 'application/json' };
  // FormData'da Content-Type'ı (multipart sınırıyla) fetch kendisi koyar.
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let cevap;
  try {
    cevap = await fetch(sunucu + yol, {
      method,
      headers,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
      signal: controller.signal,
    });
  } catch (e) {
    if (e.name === 'AbortError') {
      throw new ApiError('Sunucu zamanında cevap vermedi.', 0);
    }
    throw new ApiError(
      'Sunucuya ulaşılamıyor. Telefon ve bilgisayar aynı ağda mı, sunucu açık mı?',
      0,
    );
  } finally {
    clearTimeout(zamanlayici);
  }

  let veri = null;
  try {
    veri = await cevap.json();
  } catch {
    veri = null;
  }
  if (!cevap.ok) {
    const mesaj = (veri && typeof veri.detail === 'string' && veri.detail) || `Sunucu hatası (${cevap.status})`;
    throw new ApiError(mesaj, cevap.status);
  }
  return veri;
}

// Giriş yapmadan kullanılabilen istekler
export const baglantiTest = (sunucu) => istek(sunucu, '/api/health', { zamanAsimi: 5000 });
export const girisYap = (sunucu, password) =>
  istek(sunucu, '/api/auth/login', { method: 'POST', body: { password } });

// Giriş yaptıktan sonra kullanılan istekler
export function createApi(sunucu, token, oturumDustu) {
  const yetkili = async (yol, secenekler = {}) => {
    try {
      return await istek(sunucu, yol, { ...secenekler, token });
    } catch (e) {
      if (e.status === 401 && oturumDustu) oturumDustu(e.message);
      throw e;
    }
  };

  return {
    sunucu,
    kontrol: () => yetkili('/api/auth/check'),
    cikis: () => yetkili('/api/auth/logout', { method: 'POST' }),
    sifreDegistir: (old_password, new_password) =>
      yetkili('/api/auth/change-password', { method: 'POST', body: { old_password, new_password } }),
    mesajGonder: (message) => yetkili('/api/chat', { method: 'POST', body: { message } }),
    gorev: (id) => yetkili(`/api/tasks/${encodeURIComponent(id)}`),
    kararVer: (onayId, onayla) =>
      yetkili(`/api/approvals/${encodeURIComponent(onayId)}`, {
        method: 'POST',
        body: { decision: onayla ? 'approve' : 'reject' },
      }),
    sohbetiSifirla: () => yetkili('/api/conversations/reset', { method: 'POST' }),
    araclar: () => yetkili('/api/tools'),
    hizliEylemler: () => yetkili('/api/quick-actions'),
    durum: () => yetkili('/api/status', { zamanAsimi: 15000 }),
    sesiYaziyaCevir: async (uri) => {
      const form = new FormData();
      if (Platform.OS === 'web') {
        const blob = await (await fetch(uri)).blob(); // web önizlemesi: kayıt blob: adresinde
        form.append('dosya', blob, 'kayit.webm');
      } else {
        form.append('dosya', { uri, name: 'kayit.m4a', type: 'audio/m4a' });
      }
      return yetkili('/api/stt', { method: 'POST', form, zamanAsimi: 60000 });
    },
  };
}
