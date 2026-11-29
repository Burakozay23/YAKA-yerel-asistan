// Telefonda kalıcı olarak saklananlar: son bilinen sunucu adresi ve hızlı tuş kullanım sayıları.
// Oturum token'ı SAKLANMAZ: sadece uygulama açıkken bellekte durur. Bu yüzden uygulama her
// açılışta şifre ister.
// SecureStore, telefonun kilitli kasası gibidir: başka uygulamalar okuyamaz.
// Web önizlemesinde (npx expo start --web) SecureStore olmadığı için tarayıcı deposu kullanılır.
import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

const SUNUCU = 'ajan_sunucu';
const ESKI_TOKEN = 'ajan_token'; // ilk sürüm token'ı burada saklıyordu; artık sadece silinir
const KULLANIM = 'ajan_kullanim';

const depo =
  Platform.OS === 'web'
    ? {
        getItemAsync: async (k) => globalThis.localStorage?.getItem(k) ?? null,
        setItemAsync: async (k, v) => globalThis.localStorage?.setItem(k, v),
        deleteItemAsync: async (k) => globalThis.localStorage?.removeItem(k),
      }
    : SecureStore;

export async function sunucuYukle() {
  try {
    return (await depo.getItemAsync(SUNUCU)) || '';
  } catch {
    return '';
  }
}

export async function sunucuKaydet(sunucu) {
  try {
    await depo.setItemAsync(SUNUCU, sunucu);
  } catch {
    // kaydedilemezse bir dahaki açılışta adres yeniden bulunur
  }
}

// İlk sürümden kalmış bir token varsa sil (artık token saklanmıyor).
export async function eskiTokeniSil() {
  try {
    await depo.deleteItemAsync(ESKI_TOKEN);
  } catch {
    // silinecek bir şey yoksa sorun değil
  }
}

// Hızlı tuşların kaç kez kullanıldığı: { "k0": 3, "app_chrome": 7 }
export async function kullanimYukle() {
  try {
    return JSON.parse((await depo.getItemAsync(KULLANIM)) || '{}');
  } catch {
    return {};
  }
}

export async function kullanimKaydet(sayilar) {
  try {
    // SecureStore küçük değerler için; en çok kullanılan 30 tuşu tut
    const kirpilmis = Object.fromEntries(
      Object.entries(sayilar)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 30),
    );
    await depo.setItemAsync(KULLANIM, JSON.stringify(kirpilmis));
  } catch {
    // sayaç kaydedilemezse sadece sıralama etkilenir
  }
}
