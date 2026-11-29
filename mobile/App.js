// Uygulamanın girişi.
// Giriş yapılmamışsa sadece Giriş ekranı, yapılmışsa Sohbet ve Ayarlar ekranları gösterilir
// (Hafta 2'deki koşullu gösterim + Hafta 3'teki native-stack navigasyon).
//
// Güvenlik: Oturum token'ı sadece bellekte tutulur, telefona kaydedilmez. Bu yüzden:
// - Uygulama her açılışta şifre ister.
// - Uygulama 5 dakikadan uzun arka planda kalırsa oturum kapatılır ve şifre yeniden sorulur.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, AppState, StyleSheet, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { NavigationContainer } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';

import { createApi } from './src/api/client';
import { eskiTokeniSil, sunucuKaydet, sunucuYukle } from './src/storage/oturum';
import GirisEkrani from './src/screens/GirisEkrani';
import SohbetEkrani from './src/screens/SohbetEkrani';
import AyarlarEkrani from './src/screens/AyarlarEkrani';
import { renk } from './src/tema';

const Stack = createNativeStackNavigator();
const ARKA_PLAN_KILIT_SURESI = 5 * 60 * 1000; // ms

export default function App() {
  const [yukleniyor, setYukleniyor] = useState(true);
  const [oturum, setOturum] = useState(null); // { sunucu, token } veya null (sadece bellekte)
  const [sonSunucu, setSonSunucu] = useState('');
  const [girisMesaji, setGirisMesaji] = useState('');
  const arkaPlanaGecis = useRef(null);
  const oturumRef = useRef(null);
  oturumRef.current = oturum;

  // Token geçersiz olursa (401) giriş ekranına dön.
  const oturumDustu = useCallback((mesaj) => {
    setGirisMesaji(mesaj || 'Oturumun süresi doldu. Tekrar giriş yap.');
    setOturum(null);
  }, []);

  const api = useMemo(
    () => (oturum ? createApi(oturum.sunucu, oturum.token, oturumDustu) : null),
    [oturum, oturumDustu],
  );

  // Açılışta: son bilinen adresi yükle (şifre her zaman sorulur).
  useEffect(() => {
    (async () => {
      await eskiTokeniSil();
      setSonSunucu(await sunucuYukle());
      setYukleniyor(false);
    })();
  }, []);

  // Uygulama uzun süre arka planda kaldıysa oturumu kapat.
  useEffect(() => {
    const abonelik = AppState.addEventListener('change', (durum) => {
      if (durum === 'background') {
        arkaPlanaGecis.current = Date.now();
      } else if (durum === 'active' && arkaPlanaGecis.current) {
        const gecen = Date.now() - arkaPlanaGecis.current;
        arkaPlanaGecis.current = null;
        const aktif = oturumRef.current;
        if (aktif && gecen > ARKA_PLAN_KILIT_SURESI) {
          createApi(aktif.sunucu, aktif.token).cikis().catch(() => {});
          setGirisMesaji('Uygulama bir süre kapalı kaldı. Güvenlik için tekrar giriş yap.');
          setOturum(null);
        }
      }
    });
    return () => abonelik.remove();
  }, []);

  async function girisBasarili(sunucu, token) {
    await sunucuKaydet(sunucu);
    setSonSunucu(sunucu);
    setGirisMesaji('');
    setOturum({ sunucu, token });
  }

  async function cikisYap(mesaj) {
    try {
      await api?.cikis();
    } catch {
      // sunucuya ulaşılamasa bile oturum telefonda kapanır
    }
    setGirisMesaji(mesaj || '');
    setOturum(null);
  }

  if (yukleniyor) {
    return (
      <View style={styles.yukleniyor}>
        <ActivityIndicator size="large" color={renk.kobalt} />
      </View>
    );
  }

  return (
    <SafeAreaProvider>
      <NavigationContainer>
        <StatusBar style="dark" />
        <Stack.Navigator
          screenOptions={{
            headerStyle: { backgroundColor: renk.zemin },
            headerTintColor: renk.murekkep,
            headerTitleStyle: { fontWeight: '700', fontSize: 19 },
            headerShadowVisible: false,
            contentStyle: { backgroundColor: renk.zemin },
          }}
        >
          {oturum ? (
            <>
              <Stack.Screen name="Sohbet" options={{ title: 'Yerel Ajan' }}>
                {(props) => <SohbetEkrani {...props} api={api} />}
              </Stack.Screen>
              <Stack.Screen name="Ayarlar" options={{ title: 'Ayarlar' }}>
                {(props) => <AyarlarEkrani {...props} api={api} onCikis={cikisYap} />}
              </Stack.Screen>
            </>
          ) : (
            <Stack.Screen name="Giris" options={{ headerShown: false }}>
              {(props) => (
                <GirisEkrani
                  {...props}
                  sonSunucu={sonSunucu}
                  mesaj={girisMesaji}
                  onGiris={girisBasarili}
                />
              )}
            </Stack.Screen>
          )}
        </Stack.Navigator>
      </NavigationContainer>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  yukleniyor: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: renk.zemin },
});
