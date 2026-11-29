// Uygulamanın renkleri ve ölçüleri tek yerde durur.
// Fikir: telefon, bilgisayarın uzaktan kumandası. Hızlı eylemler klavye tuşu (keycap) gibi;
// geri kalan her şey sade ve sakin, dikkat tuşlarda ve onay kartında.
export const renk = {
  zemin: '#EEF1F4', // ekran arka planı (soğuk açık gri)
  yuzey: '#FFFFFF', // kart / tuş yüzü
  murekkep: '#1B2430', // ana yazı
  soluk: '#5B6675', // ikincil yazı
  cizgi: '#D5DCE3', // ince ayraçlar
  tusKenar: '#C3CCD6', // tuşun alt kenarı (basılma derinliği)
  kobalt: '#2B59C3', // kullanıcının sesi: mesaj balonu, gönder, tuş simgeleri
  kobaltKoyu: '#1E449B',
  kobaltSoluk: '#E4EBFA',
  amber: '#C27C0E', // onay bekleyen işlem
  amberSoluk: '#FDF3E1',
  kirmizi: '#C8372D', // hata / reddedildi
  kirmiziSoluk: '#FBE9E7',
  yesil: '#1F8A5B', // tamamlandı / hazır
  yesilSoluk: '#E3F4EC',
};

export const yaricap = { kucuk: 8, orta: 12, buyuk: 20 };

// İzin katmanındaki risk seviyelerinin ekrandaki karşılığı
export const riskBilgisi = {
  OKUMA: { etiket: 'Okuma', renk: renk.yesil },
  DUSUK: { etiket: 'Düşük', renk: renk.kobalt },
  ORTA: { etiket: 'Orta', renk: renk.amber },
  YUKSEK: { etiket: 'Yüksek', renk: renk.kirmizi },
};
