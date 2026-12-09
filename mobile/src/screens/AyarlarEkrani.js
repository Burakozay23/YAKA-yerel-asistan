// Ayarlar: bağlantı durumu, ajanın yapabildikleri (araçlar ve riskleri), şifre değiştirme, çıkış.
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import Ionicons from "@expo/vector-icons/Ionicons";

import KlavyeAlani from "../components/KlavyeAlani";
import { renk, riskBilgisi, yaricap } from "../tema";

function Satir({ etiket, deger, durumRengi }) {
  return (
    <View style={styles.satir}>
      <Text style={styles.satirEtiket}>{etiket}</Text>
      <View style={styles.satirSag}>
        {durumRengi && (
          <View style={[styles.nokta, { backgroundColor: durumRengi }]} />
        )}
        <Text style={styles.satirDeger} numberOfLines={1}>
          {deger}
        </Text>
      </View>
    </View>
  );
}

export default function AyarlarEkrani({ api, onCikis }) {
  const [durum, setDurum] = useState(null);
  const [araclar, setAraclar] = useState([]);
  const [yukleniyor, setYukleniyor] = useState(true);
  const [hata, setHata] = useState("");

  const [eskiSifre, setEskiSifre] = useState("");
  const [yeniSifre, setYeniSifre] = useState("");
  const [yeniSifre2, setYeniSifre2] = useState("");
  const [sifreMesaji, setSifreMesaji] = useState("");

  const yukle = useCallback(async () => {
    setYukleniyor(true);
    setHata("");
    try {
      const [d, a] = await Promise.all([api.durum(), api.araclar()]);
      setDurum(d);
      setAraclar(a.tools);
    } catch (e) {
      setHata(e.message);
    } finally {
      setYukleniyor(false);
    }
  }, [api]);

  useEffect(() => {
    yukle();
  }, [yukle]);

  async function sifreDegistir() {
    setSifreMesaji("");
    if (yeniSifre.length < 8) {
      setSifreMesaji("Yeni şifre en az 8 karakter olmalı.");
      return;
    }
    if (yeniSifre !== yeniSifre2) {
      setSifreMesaji("Yeni şifreler aynı değil.");
      return;
    }
    try {
      await api.sifreDegistir(eskiSifre, yeniSifre);
      // Şifre değişince sunucu tüm oturumları kapatır; tekrar giriş gerekir.
      await onCikis("Şifre değişti. Yeni şifrenle giriş yap.");
    } catch (e) {
      setSifreMesaji(e.message);
    }
  }

  return (
    <KlavyeAlani style={styles.kap}>
      <ScrollView
        style={styles.kap}
        contentContainerStyle={styles.icerik}
        keyboardShouldPersistTaps="handled"
      >
        <View style={styles.bolumBaslik}>
          <Text style={[styles.bolum, styles.ilkBolum]}>Bağlantı</Text>
          <Pressable onPress={yukle} hitSlop={8} accessibilityLabel="Yenile">
            <Ionicons name="refresh" size={20} color={renk.kobalt} />
          </Pressable>
        </View>
        <View style={styles.kart}>
          <Satir
            etiket="Bilgisayar"
            deger={api.sunucu.replace(/^https?:\/\//, "")}
          />
          {yukleniyor && (
            <ActivityIndicator color={renk.kobalt} style={styles.yukleniyor} />
          )}
          {hata !== "" && <Text style={styles.hata}>{hata}</Text>}
          {durum && (
            <>
              <Satir
                etiket="Model"
                deger={
                  durum.ollama_hazir
                    ? durum.model
                    : `${durum.model} (hazır değil)`
                }
                durumRengi={durum.ollama_hazir ? renk.yesil : renk.kirmizi}
              />
              {Object.entries(durum.mcp || {}).map(([ad, s]) => (
                <Satir
                  key={ad}
                  etiket={`MCP: ${ad}`}
                  deger={s}
                  durumRengi={s.startsWith("bağlı") ? renk.yesil : renk.kirmizi}
                />
              ))}
              {durum.arac_secici && (
                <Satir
                  etiket="Araç seçici"
                  deger={
                    !durum.arac_secici.acik
                      ? "Kapalı (tüm araçlar gider)"
                      : durum.arac_secici.hazir
                        ? `Açık, her mesajda ${durum.arac_secici.k} araç`
                        : "Hazır değil (tüm araçlar gider)"
                  }
                  durumRengi={
                    durum.arac_secici.acik && !durum.arac_secici.hazir ? renk.kirmizi : undefined
                  }
                />
              )}
              {durum.ses && (
                <Satir
                  etiket="Sesli komut"
                  deger={
                    !durum.ses.acik
                      ? 'Kapalı'
                      : durum.ses.hazir
                        ? `Hazır (${durum.ses.model}, ${durum.ses.cihaz === 'cuda' ? 'ekran kartı' : 'işlemci'})`
                        : durum.ses.yukleniyor
                          ? 'Model yükleniyor…'
                          : `Hazır değil: ${durum.ses.not || 'bilinmeyen neden'}`
                  }
                  durumRengi={durum.ses.acik && !durum.ses.hazir && !durum.ses.yukleniyor ? renk.kirmizi : undefined}
                />
              )}
              <Satir
                etiket="Sohbet geçmişi"
                deger={durum.sohbet_gecmisi ? "Açık" : "Kapalı"}
              />
            </>
          )}
        </View>

        <Text style={styles.bolum}>YAKA'nın yapabildikleri</Text>
        <Text style={styles.aciklama}>
          Yüksek riskli işlemler yapılmadan önce telefonuna onay kartı gelir.
        </Text>
        <View style={styles.kart}>
          {araclar.map((arac, i) => {
            const risk = riskBilgisi[arac.risk];
            return (
              <View
                key={arac.name}
                style={[
                  styles.arac,
                  i < araclar.length - 1 && styles.aracAyrac,
                ]}
              >
                <View style={styles.esnek}>
                  <Text style={styles.aracOzet}>{arac.summary}</Text>
                  <Text style={styles.aracAd}>{arac.name}</Text>
                </View>
                {risk && (
                  <View style={[styles.riskHap, { borderColor: risk.renk }]}>
                    <Text style={[styles.riskYazi, { color: risk.renk }]}>
                      {risk.etiket}
                    </Text>
                  </View>
                )}
              </View>
            );
          })}
        </View>

        <Text style={styles.bolum}>Şifreyi değiştir</Text>
        <View style={[styles.kart, styles.form]}>
          <TextInput
            style={styles.girdi}
            placeholder="Mevcut şifre"
            placeholderTextColor={renk.soluk}
            secureTextEntry
            value={eskiSifre}
            onChangeText={setEskiSifre}
            autoCapitalize="none"
          />
          <TextInput
            style={styles.girdi}
            placeholder="Yeni şifre"
            placeholderTextColor={renk.soluk}
            secureTextEntry
            value={yeniSifre}
            onChangeText={setYeniSifre}
            autoCapitalize="none"
          />
          <TextInput
            style={styles.girdi}
            placeholder="Yeni şifre (tekrar)"
            placeholderTextColor={renk.soluk}
            secureTextEntry
            value={yeniSifre2}
            onChangeText={setYeniSifre2}
            autoCapitalize="none"
          />
          {sifreMesaji !== "" && <Text style={styles.hata}>{sifreMesaji}</Text>}
          <Pressable
            style={({ pressed }) => [styles.buton, pressed && styles.basili]}
            onPress={sifreDegistir}
          >
            <Text style={styles.butonYazi}>Şifreyi değiştir</Text>
          </Pressable>
        </View>

        <Pressable style={styles.cikis} onPress={() => onCikis()}>
          <Ionicons name="log-out-outline" size={20} color={renk.kirmizi} />
          <Text style={styles.cikisYazi}>Çıkış yap</Text>
        </Pressable>
      </ScrollView>
    </KlavyeAlani>
  );
}

const styles = StyleSheet.create({
  kap: { flex: 1, backgroundColor: renk.zemin },
  icerik: { paddingHorizontal: 16, paddingTop: 4, paddingBottom: 48 },
  bolumBaslik: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  bolum: {
    fontSize: 17,
    fontWeight: "700",
    color: renk.murekkep,
    marginTop: 24,
    marginBottom: 8,
  },
  ilkBolum: { marginTop: 8 },
  aciklama: {
    fontSize: 14,
    color: renk.soluk,
    marginTop: -4,
    marginBottom: 10,
    lineHeight: 20,
  },
  kart: {
    backgroundColor: renk.yuzey,
    borderRadius: yaricap.orta,
    borderWidth: 1,
    borderColor: renk.cizgi,
    paddingHorizontal: 14,
    paddingVertical: 4,
  },
  form: { paddingVertical: 14, gap: 10 },
  satir: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 11,
    gap: 12,
  },
  satirEtiket: { fontSize: 15, color: renk.soluk },
  satirSag: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    flexShrink: 1,
  },
  satirDeger: {
    fontSize: 15,
    color: renk.murekkep,
    fontWeight: "500",
    flexShrink: 1,
  },
  nokta: { width: 8, height: 8, borderRadius: 4 },
  yukleniyor: { paddingVertical: 8 },
  hata: {
    color: renk.kirmizi,
    fontSize: 14,
    lineHeight: 20,
    paddingVertical: 6,
  },
  arac: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingVertical: 11,
  },
  aracAyrac: { borderBottomWidth: 1, borderBottomColor: renk.zemin },
  esnek: { flex: 1 },
  aracOzet: { fontSize: 14.5, color: renk.murekkep, lineHeight: 20 },
  aracAd: { fontSize: 12, color: renk.soluk, marginTop: 2 },
  riskHap: {
    borderWidth: 1,
    borderRadius: 10,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  riskYazi: { fontSize: 12, fontWeight: "600" },
  girdi: {
    borderWidth: 1,
    borderColor: renk.cizgi,
    borderRadius: yaricap.kucuk + 2,
    paddingHorizontal: 12,
    paddingVertical: 11,
    fontSize: 15,
    color: renk.murekkep,
    backgroundColor: renk.zemin,
  },
  buton: {
    backgroundColor: renk.kobalt,
    paddingVertical: 13,
    borderRadius: yaricap.kucuk + 2,
    alignItems: "center",
    borderBottomWidth: 3,
    borderBottomColor: renk.kobaltKoyu,
  },
  basili: { borderBottomWidth: 1, marginTop: 2 },
  butonYazi: { color: "#fff", fontWeight: "700", fontSize: 16 },
  cikis: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    marginTop: 32,
    paddingVertical: 14,
    borderRadius: yaricap.orta,
    borderWidth: 1,
    borderColor: "#EBC0BB",
    backgroundColor: renk.kirmiziSoluk,
  },
  cikisYazi: { color: renk.kirmizi, fontWeight: "700", fontSize: 16 },
});
