import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { IMG, type ImgDict } from "./i18n-image";

/**
 * Tiny dictionary-based i18n for Stitch Studio. The app name ("Stitch Studio")
 * is intentionally not translated. Thread names come from the file and are
 * shown as-is.
 */

export const LANGUAGES = {
  en: "English",
  es: "Español",
  fr: "Français",
  de: "Deutsch",
  pt: "Português",
  it: "Italiano",
} as const;

export type Lang = keyof typeof LANGUAGES;

const en = {
  tagline:
    "Open a machine embroidery file (Brother PES, DST, JEF, EXP, VP3…), preview it, make quick edits, and download the result.",
  dropHere: "Drop a file here or click to browse",
  maxSize: "Max 10 MB",
  language: "Language",
  home: "Home",
  rendering: "Rendering…",
  loading: "Loading…",
  reset: "Reset",
  resetTitle: "Discard all edits",
  openAnother: "Open another",
  dismiss: "Dismiss",
  sewOut: "Sew-out",
  showJumps: "Show jumps",
  darkFabric: "Dark fabric",
  design: "Design",
  name: "Name",
  size: "Size",
  stitches: "Stitches",
  colors: "Colors",
  trimsJumps: "Trims / jumps",
  hoop: "Hoop",
  transform: "Transform",
  rotateLeft: "Rotate 90° left",
  rotateRight: "Rotate 90° right",
  mirrorH: "Mirror left/right",
  mirrorV: "Mirror top/bottom",
  resize: "Resize",
  apply: "Apply",
  resizeNote: "Resizing keeps the same stitch count, so density changes. Stay within ±20% for best results.",
  threadColors: "Thread colors",
  inSewingOrder: "in sewing order",
  changeColor: "Change color",
  showInPreview: "Show in preview",
  hideInPreview: "Hide in preview",
  deleteBlock: "Delete this color block from the design",
  stitchCount: (n: string) => `${n} stitches`,
  custom: "Custom",
  edits: "Edits",
  undo: "Undo",
  noEdits: "No edits yet.",
  download: "Download",
  saving: "Saving…",
  dstNote: "DST files don't store thread colors.",
  svgImage: "SVG image",
  pngImage: "PNG image",
  opRecolor: (n: number, color: string) => `Color ${n} → ${color}`,
  opDelete: (n: number) => `Deleted color ${n}`,
  opRotateLeft: (d: number) => `Rotated left ${d}°`,
  opRotateRight: (d: number) => `Rotated right ${d}°`,
  opMirrorH: "Mirrored left/right",
  opMirrorV: "Mirrored top/bottom",
  opResize: (p: number) => `Resized to ${p}%`,
  opRename: (name: string) => `Renamed to “${name}”`,
  errors: {
    unsupported_file_type: "This file type isn't supported.",
    unreadable_file: "This file couldn't be read. It may be damaged or not an embroidery file.",
    no_stitches: "This file contains no stitches.",
    design_too_large: "This design is too large.",
    unsupported_export_format: "That download format isn't supported.",
    invalid_color: "That color isn't valid.",
    no_such_block: "That color block doesn't exist.",
    last_block: "You can't delete the only color block.",
    file_too_large: "The file is too large (max 10 MB).",
    invalid_edits: "That edit couldn't be applied.",
    network: "Couldn't reach the server.",
  } as Record<string, string>,
};

type BaseDict = typeof en;

/** All UI strings for one language; image-flow strings live under `img`. */
export type Dict = BaseDict & { img: ImgDict };

const es: BaseDict = {
  tagline:
    "Abre un archivo de bordado a máquina (Brother PES, DST, JEF, EXP, VP3…), previsualízalo, haz ediciones rápidas y descarga el resultado.",
  dropHere: "Suelta un archivo aquí o haz clic para buscarlo",
  maxSize: "Máx. 10 MB",
  language: "Idioma",
  home: "Inicio",
  rendering: "Generando vista…",
  loading: "Cargando…",
  reset: "Restablecer",
  resetTitle: "Descartar todas las ediciones",
  openAnother: "Abrir otro",
  dismiss: "Cerrar",
  sewOut: "Bordado",
  showJumps: "Mostrar saltos",
  darkFabric: "Tela oscura",
  design: "Diseño",
  name: "Nombre",
  size: "Tamaño",
  stitches: "Puntadas",
  colors: "Colores",
  trimsJumps: "Cortes / saltos",
  hoop: "Bastidor",
  transform: "Transformar",
  rotateLeft: "Girar 90° a la izquierda",
  rotateRight: "Girar 90° a la derecha",
  mirrorH: "Reflejar horizontalmente",
  mirrorV: "Reflejar verticalmente",
  resize: "Escalar",
  apply: "Aplicar",
  resizeNote:
    "Al escalar se conserva el número de puntadas, así que cambia la densidad. Para mejores resultados, no pases de ±20\u00a0%.",
  threadColors: "Colores de hilo",
  inSewingOrder: "en orden de bordado",
  changeColor: "Cambiar color",
  showInPreview: "Mostrar en la vista previa",
  hideInPreview: "Ocultar en la vista previa",
  deleteBlock: "Eliminar este bloque de color del diseño",
  stitchCount: (n) => `${n} puntadas`,
  custom: "Personalizado",
  edits: "Ediciones",
  undo: "Deshacer",
  noEdits: "Aún no hay ediciones.",
  download: "Descargar",
  saving: "Guardando…",
  dstNote: "Los archivos DST no guardan los colores de hilo.",
  svgImage: "Imagen SVG",
  pngImage: "Imagen PNG",
  opRecolor: (n, color) => `Color ${n} → ${color}`,
  opDelete: (n) => `Color ${n} eliminado`,
  opRotateLeft: (d) => `Girado ${d}° a la izquierda`,
  opRotateRight: (d) => `Girado ${d}° a la derecha`,
  opMirrorH: "Reflejado horizontalmente",
  opMirrorV: "Reflejado verticalmente",
  opResize: (p) => `Escalado al ${p} %`,
  opRename: (name) => `Renombrado a «${name}»`,
  errors: {
    unsupported_file_type: "Este tipo de archivo no es compatible.",
    unreadable_file: "No se pudo leer el archivo. Puede estar dañado o no ser un archivo de bordado.",
    no_stitches: "Este archivo no contiene puntadas.",
    design_too_large: "Este diseño es demasiado grande.",
    unsupported_export_format: "Ese formato de descarga no es compatible.",
    invalid_color: "Ese color no es válido.",
    no_such_block: "Ese bloque de color no existe.",
    last_block: "No puedes eliminar el único bloque de color.",
    file_too_large: "El archivo es demasiado grande (máx. 10 MB).",
    invalid_edits: "No se pudo aplicar esa edición.",
    network: "No se pudo conectar con el servidor.",
  },
};

const fr: BaseDict = {
  tagline:
    "Ouvrez un fichier de broderie machine (Brother PES, DST, JEF, EXP, VP3…), prévisualisez-le, faites des retouches rapides et téléchargez le résultat.",
  dropHere: "Déposez un fichier ici ou cliquez pour parcourir",
  maxSize: "10 Mo max.",
  language: "Langue",
  home: "Accueil",
  rendering: "Rendu en cours…",
  loading: "Chargement…",
  reset: "Réinitialiser",
  resetTitle: "Annuler toutes les modifications",
  openAnother: "Ouvrir un autre",
  dismiss: "Fermer",
  sewOut: "Broderie",
  showJumps: "Afficher les sauts",
  darkFabric: "Tissu foncé",
  design: "Motif",
  name: "Nom",
  size: "Taille",
  stitches: "Points",
  colors: "Couleurs",
  trimsJumps: "Coupes / sauts",
  hoop: "Cadre",
  transform: "Transformer",
  rotateLeft: "Pivoter de 90° à gauche",
  rotateRight: "Pivoter de 90° à droite",
  mirrorH: "Miroir gauche/droite",
  mirrorV: "Miroir haut/bas",
  resize: "Redimensionner",
  apply: "Appliquer",
  resizeNote:
    "Le redimensionnement conserve le nombre de points, la densité change donc. Restez dans ±20\u00a0% pour un meilleur résultat.",
  threadColors: "Couleurs de fil",
  inSewingOrder: "dans l'ordre de broderie",
  changeColor: "Changer la couleur",
  showInPreview: "Afficher dans l'aperçu",
  hideInPreview: "Masquer dans l'aperçu",
  deleteBlock: "Supprimer ce bloc de couleur du motif",
  stitchCount: (n) => `${n} points`,
  custom: "Personnalisé",
  edits: "Modifications",
  undo: "Annuler",
  noEdits: "Aucune modification.",
  download: "Télécharger",
  saving: "Enregistrement…",
  dstNote: "Les fichiers DST n'enregistrent pas les couleurs de fil.",
  svgImage: "Image SVG",
  pngImage: "Image PNG",
  opRecolor: (n, color) => `Couleur ${n} → ${color}`,
  opDelete: (n) => `Couleur ${n} supprimée`,
  opRotateLeft: (d) => `Pivoté de ${d}° à gauche`,
  opRotateRight: (d) => `Pivoté de ${d}° à droite`,
  opMirrorH: "Miroir gauche/droite",
  opMirrorV: "Miroir haut/bas",
  opResize: (p) => `Redimensionné à ${p} %`,
  opRename: (name) => `Renommé en « ${name} »`,
  errors: {
    unsupported_file_type: "Ce type de fichier n'est pas pris en charge.",
    unreadable_file: "Impossible de lire ce fichier. Il est peut-être endommagé ou n'est pas un fichier de broderie.",
    no_stitches: "Ce fichier ne contient aucun point.",
    design_too_large: "Ce motif est trop grand.",
    unsupported_export_format: "Ce format de téléchargement n'est pas pris en charge.",
    invalid_color: "Cette couleur n'est pas valide.",
    no_such_block: "Ce bloc de couleur n'existe pas.",
    last_block: "Impossible de supprimer le seul bloc de couleur.",
    file_too_large: "Le fichier est trop volumineux (10 Mo max.).",
    invalid_edits: "Impossible d'appliquer cette modification.",
    network: "Impossible de joindre le serveur.",
  },
};

const de: BaseDict = {
  tagline:
    "Öffne eine Maschinenstickdatei (Brother PES, DST, JEF, EXP, VP3…), sieh sie dir an, nimm schnelle Änderungen vor und lade das Ergebnis herunter.",
  dropHere: "Datei hier ablegen oder zum Auswählen klicken",
  maxSize: "Max. 10 MB",
  language: "Sprache",
  home: "Startseite",
  rendering: "Wird gerendert…",
  loading: "Wird geladen…",
  reset: "Zurücksetzen",
  resetTitle: "Alle Änderungen verwerfen",
  openAnother: "Andere öffnen",
  dismiss: "Schließen",
  sewOut: "Stickablauf",
  showJumps: "Sprünge zeigen",
  darkFabric: "Dunkler Stoff",
  design: "Motiv",
  name: "Name",
  size: "Größe",
  stitches: "Stiche",
  colors: "Farben",
  trimsJumps: "Fadenschnitte / Sprünge",
  hoop: "Rahmen",
  transform: "Transformieren",
  rotateLeft: "90° nach links drehen",
  rotateRight: "90° nach rechts drehen",
  mirrorH: "Horizontal spiegeln",
  mirrorV: "Vertikal spiegeln",
  resize: "Skalieren",
  apply: "Anwenden",
  resizeNote:
    "Beim Skalieren bleibt die Stichzahl gleich, daher ändert sich die Dichte. Für beste Ergebnisse innerhalb von ±20\u00a0% bleiben.",
  threadColors: "Garnfarben",
  inSewingOrder: "in Stickreihenfolge",
  changeColor: "Farbe ändern",
  showInPreview: "In der Vorschau zeigen",
  hideInPreview: "In der Vorschau ausblenden",
  deleteBlock: "Diesen Farbblock aus dem Motiv löschen",
  stitchCount: (n) => `${n} Stiche`,
  custom: "Benutzerdefiniert",
  edits: "Änderungen",
  undo: "Rückgängig",
  noEdits: "Noch keine Änderungen.",
  download: "Herunterladen",
  saving: "Wird gespeichert…",
  dstNote: "DST-Dateien speichern keine Garnfarben.",
  svgImage: "SVG-Bild",
  pngImage: "PNG-Bild",
  opRecolor: (n, color) => `Farbe ${n} → ${color}`,
  opDelete: (n) => `Farbe ${n} gelöscht`,
  opRotateLeft: (d) => `${d}° nach links gedreht`,
  opRotateRight: (d) => `${d}° nach rechts gedreht`,
  opMirrorH: "Horizontal gespiegelt",
  opMirrorV: "Vertikal gespiegelt",
  opResize: (p) => `Auf ${p} % skaliert`,
  opRename: (name) => `Umbenannt in „${name}“`,
  errors: {
    unsupported_file_type: "Dieser Dateityp wird nicht unterstützt.",
    unreadable_file: "Die Datei konnte nicht gelesen werden. Sie ist evtl. beschädigt oder keine Stickdatei.",
    no_stitches: "Diese Datei enthält keine Stiche.",
    design_too_large: "Dieses Motiv ist zu groß.",
    unsupported_export_format: "Dieses Download-Format wird nicht unterstützt.",
    invalid_color: "Diese Farbe ist ungültig.",
    no_such_block: "Dieser Farbblock existiert nicht.",
    last_block: "Der einzige Farbblock kann nicht gelöscht werden.",
    file_too_large: "Die Datei ist zu groß (max. 10 MB).",
    invalid_edits: "Diese Änderung konnte nicht angewendet werden.",
    network: "Der Server ist nicht erreichbar.",
  },
};

const pt: BaseDict = {
  tagline:
    "Abra um arquivo de bordado à máquina (Brother PES, DST, JEF, EXP, VP3…), visualize-o, faça edições rápidas e baixe o resultado.",
  dropHere: "Solte um arquivo aqui ou clique para procurar",
  maxSize: "Máx. 10 MB",
  language: "Idioma",
  home: "Início",
  rendering: "Gerando visualização…",
  loading: "Carregando…",
  reset: "Redefinir",
  resetTitle: "Descartar todas as edições",
  openAnother: "Abrir outro",
  dismiss: "Fechar",
  sewOut: "Bordado",
  showJumps: "Mostrar saltos",
  darkFabric: "Tecido escuro",
  design: "Desenho",
  name: "Nome",
  size: "Tamanho",
  stitches: "Pontos",
  colors: "Cores",
  trimsJumps: "Cortes / saltos",
  hoop: "Bastidor",
  transform: "Transformar",
  rotateLeft: "Girar 90° para a esquerda",
  rotateRight: "Girar 90° para a direita",
  mirrorH: "Espelhar horizontalmente",
  mirrorV: "Espelhar verticalmente",
  resize: "Redimensionar",
  apply: "Aplicar",
  resizeNote:
    "Redimensionar mantém o número de pontos, então a densidade muda. Para melhores resultados, fique dentro de ±20%.",
  threadColors: "Cores de linha",
  inSewingOrder: "na ordem de bordado",
  changeColor: "Mudar cor",
  showInPreview: "Mostrar na visualização",
  hideInPreview: "Ocultar na visualização",
  deleteBlock: "Excluir este bloco de cor do desenho",
  stitchCount: (n) => `${n} pontos`,
  custom: "Personalizada",
  edits: "Edições",
  undo: "Desfazer",
  noEdits: "Nenhuma edição ainda.",
  download: "Baixar",
  saving: "Salvando…",
  dstNote: "Arquivos DST não armazenam as cores de linha.",
  svgImage: "Imagem SVG",
  pngImage: "Imagem PNG",
  opRecolor: (n, color) => `Cor ${n} → ${color}`,
  opDelete: (n) => `Cor ${n} excluída`,
  opRotateLeft: (d) => `Girado ${d}° para a esquerda`,
  opRotateRight: (d) => `Girado ${d}° para a direita`,
  opMirrorH: "Espelhado horizontalmente",
  opMirrorV: "Espelhado verticalmente",
  opResize: (p) => `Redimensionado para ${p}%`,
  opRename: (name) => `Renomeado para “${name}”`,
  errors: {
    unsupported_file_type: "Este tipo de arquivo não é suportado.",
    unreadable_file: "Não foi possível ler o arquivo. Ele pode estar danificado ou não ser um arquivo de bordado.",
    no_stitches: "Este arquivo não contém pontos.",
    design_too_large: "Este desenho é grande demais.",
    unsupported_export_format: "Esse formato de download não é suportado.",
    invalid_color: "Essa cor não é válida.",
    no_such_block: "Esse bloco de cor não existe.",
    last_block: "Não é possível excluir o único bloco de cor.",
    file_too_large: "O arquivo é grande demais (máx. 10 MB).",
    invalid_edits: "Não foi possível aplicar essa edição.",
    network: "Não foi possível conectar ao servidor.",
  },
};

const it: BaseDict = {
  tagline:
    "Apri un file di ricamo a macchina (Brother PES, DST, JEF, EXP, VP3…), visualizzalo in anteprima, fai modifiche rapide e scarica il risultato.",
  dropHere: "Trascina qui un file o fai clic per sfogliare",
  maxSize: "Max 10 MB",
  language: "Lingua",
  home: "Home",
  rendering: "Rendering in corso…",
  loading: "Caricamento…",
  reset: "Ripristina",
  resetTitle: "Annulla tutte le modifiche",
  openAnother: "Apri un altro",
  dismiss: "Chiudi",
  sewOut: "Ricamo",
  showJumps: "Mostra salti",
  darkFabric: "Tessuto scuro",
  design: "Disegno",
  name: "Nome",
  size: "Dimensioni",
  stitches: "Punti",
  colors: "Colori",
  trimsJumps: "Tagli / salti",
  hoop: "Telaio",
  transform: "Trasforma",
  rotateLeft: "Ruota di 90° a sinistra",
  rotateRight: "Ruota di 90° a destra",
  mirrorH: "Specchia orizzontalmente",
  mirrorV: "Specchia verticalmente",
  resize: "Ridimensiona",
  apply: "Applica",
  resizeNote:
    "Il ridimensionamento mantiene lo stesso numero di punti, quindi la densità cambia. Resta entro ±20% per risultati migliori.",
  threadColors: "Colori del filo",
  inSewingOrder: "in ordine di ricamo",
  changeColor: "Cambia colore",
  showInPreview: "Mostra nell'anteprima",
  hideInPreview: "Nascondi nell'anteprima",
  deleteBlock: "Elimina questo blocco di colore dal disegno",
  stitchCount: (n) => `${n} punti`,
  custom: "Personalizzato",
  edits: "Modifiche",
  undo: "Annulla",
  noEdits: "Nessuna modifica.",
  download: "Scarica",
  saving: "Salvataggio…",
  dstNote: "I file DST non memorizzano i colori del filo.",
  svgImage: "Immagine SVG",
  pngImage: "Immagine PNG",
  opRecolor: (n, color) => `Colore ${n} → ${color}`,
  opDelete: (n) => `Colore ${n} eliminato`,
  opRotateLeft: (d) => `Ruotato di ${d}° a sinistra`,
  opRotateRight: (d) => `Ruotato di ${d}° a destra`,
  opMirrorH: "Specchiato orizzontalmente",
  opMirrorV: "Specchiato verticalmente",
  opResize: (p) => `Ridimensionato al ${p}%`,
  opRename: (name) => `Rinominato in «${name}»`,
  errors: {
    unsupported_file_type: "Questo tipo di file non è supportato.",
    unreadable_file: "Impossibile leggere il file. Potrebbe essere danneggiato o non essere un file di ricamo.",
    no_stitches: "Questo file non contiene punti.",
    design_too_large: "Questo disegno è troppo grande.",
    unsupported_export_format: "Questo formato di download non è supportato.",
    invalid_color: "Questo colore non è valido.",
    no_such_block: "Questo blocco di colore non esiste.",
    last_block: "Non puoi eliminare l'unico blocco di colore.",
    file_too_large: "Il file è troppo grande (max 10 MB).",
    invalid_edits: "Impossibile applicare questa modifica.",
    network: "Impossibile raggiungere il server.",
  },
};

const DICTS: Record<Lang, BaseDict> = { en, es, fr, de, pt, it };
const STORAGE_KEY = "embroidery.lang";

function isLang(v: unknown): v is Lang {
  return typeof v === "string" && v in LANGUAGES;
}

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (isLang(saved)) return saved;
  } catch {
    // Storage can be unavailable (private mode); fall back to the browser language.
  }
  for (const tag of navigator.languages ?? [navigator.language]) {
    const base = tag.slice(0, 2).toLowerCase();
    if (isLang(base)) return base;
  }
  return "en";
}

interface I18n {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: Dict;
  /** Locale-aware number formatting. */
  num: (n: number) => string;
}

const I18nContext = createContext<I18n | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const value = useMemo<I18n>(() => {
    const fmt = new Intl.NumberFormat(lang);
    return {
      lang,
      t: { ...DICTS[lang], img: IMG[lang] },
      num: (n) => fmt.format(n),
      setLang: (l) => {
        setLangState(l);
        try {
          localStorage.setItem(STORAGE_KEY, l);
        } catch {
          // Not persisted; the choice still applies for this visit.
        }
      },
    };
  }, [lang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18n {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}

export function LanguageSelect({ className = "" }: { className?: string }) {
  const { lang, setLang, t } = useI18n();
  return (
    <label className={`inline-flex items-center gap-1.5 text-sm text-stone-600 ${className}`}>
      <span aria-hidden>🌐</span>
      <span className="sr-only">{t.language}</span>
      <select
        value={lang}
        onChange={(e) => setLang(e.target.value as Lang)}
        className="rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm"
      >
        {Object.entries(LANGUAGES).map(([code, label]) => (
          <option key={code} value={code}>
            {label}
          </option>
        ))}
      </select>
    </label>
  );
}
