// Klavye açılınca içeriği klavyenin üstüne iten kap.
//
// Neden React Native'in KeyboardAvoidingView'ını Android'de kullanmıyoruz?
// Expo SDK 54'te Android uygulamaları kenardan kenara (edge-to-edge) çizilir ve pencere klavyeye
// göre küçülmez. KeyboardAvoidingView ise klavye KAPANDIĞINDA gelen olaydaki koordinatlarla
// boşluğu yeniden hesaplar; bu koordinatlar kenardan kenara modda sıfır vermediği için klavye
// kapandıktan sonra ekranın altında boş bir alan kalıyordu.
// Burada boşluğu kendimiz yönetiyoruz: klavye açıkken klavye yüksekliği kadar, kapanınca kesin 0.
import { useEffect, useState } from 'react';
import { Keyboard, KeyboardAvoidingView, Platform, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

export default function KlavyeAlani({ style, ustBosluk = 0, children }) {
  const kenar = useSafeAreaInsets();
  const [bosluk, setBosluk] = useState(0);

  useEffect(() => {
    if (Platform.OS !== 'android') return undefined;
    // Android'in bildirdiği yükseklik alttaki gezinme çubuğunu içermez; onu güvenli alan payıyla ekliyoruz.
    const ac = Keyboard.addListener('keyboardDidShow', (e) =>
      setBosluk(Math.max(0, (e?.endCoordinates?.height || 0) + kenar.bottom)),
    );
    const kapa = Keyboard.addListener('keyboardDidHide', () => setBosluk(0));
    return () => {
      ac.remove();
      kapa.remove();
    };
  }, [kenar.bottom]);

  if (Platform.OS === 'ios') {
    return (
      <KeyboardAvoidingView style={style} behavior="padding" keyboardVerticalOffset={ustBosluk}>
        {children}
      </KeyboardAvoidingView>
    );
  }
  return <View style={[style, { paddingBottom: bosluk }]}>{children}</View>;
}
