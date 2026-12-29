# Arrière-plan de la page de connexion

Fichier : `assets/login/background.jpg` (1920 × 1080, JPEG, environ 340 Ko).
Utilisé par `src/ui_login.py`. Il est lu sur le disque : la connexion fonctionne
sans Internet.

## Origine

- **Image** : image n° 812 de la vidéo
  `videos/input/nouvelles/trafic_dense_e18_lysaker.mp4`. Source : Wikimedia
  Commons, « E18-Lysaker (02).ogv », auteur Kjetil_r. Œuvre placée dans le
  **domaine public** par son auteur (voir `docs/NOUVELLES_VIDEOS.md`).
- **Annotations** : produites par le système du projet, non dessinées à la
  main. Le détecteur est `models/best_5classes_v1.pt` (modèle expérimental),
  avec un suivi ByteTrack sur les 150 images précédentes pour les
  identifiants et les traces. Seules les détections de confiance ≥ 0,45 sont
  dessinées. La ligne de comptage est le `line_y` de
  `configs/nouv_trafic_dense_e18_lysaker.json`.
- **Mise en forme** : étalonnage bleu nuit, vignettage, grille légère et
  bandeau d'information (« VIDEO · E18 LYSAKER · 30 FPS · FRAME 812 » : vidéo
  enregistrée, pas un flux en direct). La page de
  connexion ajoute un voile sombre et la carte translucide.
- **Générateur** : `tools/generer_fond_connexion.py`.

## Ce que l'image montre, et ce qu'elle ne montre pas

- Comptes réels sur cette image : CAR 19, BUS 1, TRUCK 2, **MOTORCYCLE 0**.
  Aucune image de cette vidéo ne contient à la fois une moto, un bus et un
  camion détectés. La légende affiche donc 0 au lieu d'une moto inventée.
- L'image est **décorative**. Ce n'est pas un résultat de validation du
  comptage ni du détecteur.
