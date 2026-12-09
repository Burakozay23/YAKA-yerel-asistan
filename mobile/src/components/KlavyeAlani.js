// Android'de KeyboardAvoidingView, edge-to-edge modda klavye kapanınca altta boşluk bırakıyor;
// bu yüzden alt boşluk klavye olaylarıyla elle yönetilir.
import { useEffect, useState } from 'react';
import { Keyboard, KeyboardAvoidingView, Platform, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

export default function KlavyeAlani({ style, ustBosluk = 0, children }) {
  const kenar = useSafeAreaInsets();
  const [bosluk, setBosluk] = useState(0);

  useEffect(() => {
    if (Platform.OS !== 'android') return undefined;
    // Bildirilen yükseklik gezinme çubuğunu içermez; güvenli alan payı eklenir.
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
