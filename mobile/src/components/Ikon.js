// Config'ten gelen simge adı Ionicons'ta varsa simgeyi, yoksa metni (ör. emoji) gösterir.
import { Text } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';

export default function Ikon({ ad, boyut = 22, renk }) {
  if (ad && Ionicons.glyphMap && Ionicons.glyphMap[ad] !== undefined) {
    return <Ionicons name={ad} size={boyut} color={renk} />;
  }
  return <Text style={{ fontSize: boyut - 2 }}>{ad || '•'}</Text>;
}
