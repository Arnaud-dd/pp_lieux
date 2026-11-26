# pp-lieux

Base des lieux d'Île-de-France (restos, cafés, commerces, musées, parcs…) pour la recherche de l'Itinéraire de Parisien Pressé.

- Source : OpenStreetMap, extrait Île-de-France de Geofabrik. © les contributeurs d'OpenStreetMap, licence ODbL. Cette base dérivée est publiée sous la même licence.
- Le workflow **Lieux** tourne le 2 de chaque mois : il télécharge l'extrait, garde les lieux utiles (ni bureaux, ni parkings, ni stations Vélib', ni distributeurs…), et publie sur GitHub Pages :
  - `index.json` : date, nombre de lieux, liste des fichiers ;
  - `p/<début de mot>.json` : les lieux dont un mot du nom commence par ces lettres (au plus ~120 Ko chacun).
- L'appli ne télécharge que le petit fichier des lettres tapées.
