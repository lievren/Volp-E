
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>
#include <string.h>
#include <ctype.h>
#include <math.h>

// =======================================
// VOLP-E EYES V0.11
// AUTONOMOUS LIFE ENGINE
// Arduino Uno + PCA9685
// =======================================

Adafruit_PWMServoDriver pwm(0x40);

// 5 indices historiques : 0, 1, 2, 4, 5 ; axe Y separe sur canal 3
// Canal 3 : axe vertical independant, calibration 1050 / 1480 / 1730 us

const byte NB = 5;

const byte CANAL[NB] = {
  0, 1, 2, 4, 5
};

// Limites de fonctionnement securisees
// Valeurs en microsecondes
const int MIN_US[NB] = {
  1100, 1660, 1320, 810, 1620
};

const int MAX_US[NB] = {
  2400, 2210, 1760, 1240, 2420
};

// Centres / repos
// Canal 0 = horizontal
// Autres = ouvertures normalisees
const int CENTRE_X = 1680;

// 1=sup G, 2=inf G, 4=sup D, 5=inf D
// true : augmenter les us ouvre
const bool OUVRE_PLUS[NB] = {
  true, true, false, false, true
};

const float MARGE = 0.15f;
const float REPOS = 0.65f;

// Coordonnees internes
// 0 = regard horizontal -1 a +1
// 1..4 = ouverture 0 a 1
float pos[NB] = {
  0, REPOS, REPOS, REPOS, REPOS
};

float depart[NB];
float cible[NB];

unsigned long debutMvt = 0;
unsigned long dureeMvt = 1;
unsigned long derniereFrame = 0;

bool mouvementActif = false;
bool demarre = false;
bool idle = true;

// GAZE_X_V1: axe horizontal independant des poses/blinks des paupieres.
// Bail expire apres 1000 ms ; aucune reprise apres STOP sans START.
bool tracking = false;
float gazeCible = 0.0f;
float gazeVitesse = 0.0f;
unsigned long dernierGaze = 0;
const unsigned long GAZE_BAIL_MS = 1000;
const float GAZE_VMAX = 0.70f; // -1..1 par seconde (0.35 plage normalisee)
const float GAZE_ACCEL = 1.60f;

// Y positif = regard vers le haut. Calibration operateur, marge 20 us.
const int Y_MIN_US=1070, Y_CENTRE_US=1480, Y_MAX_US=1710;
float verticalPosition=0, verticalCible=0, verticalVitesse=0;
const float Y_VMAX=.40f, Y_ACCEL=1.0f;
// Couplage propose, a valider physiquement : ouverture normalisee par axe Y.
// Les sens PWM individuels restent dans OUVRE_PLUS ; limites inchangees.
const float LID_Y_GAIN[NB]={0,.12f,-.12f,.12f,-.12f};
float lidFollow=0;
int lastPulse[6]={-1,-1,-1,-1,-1,-1};
void ecrireServo(byte channel,int us) {
  if (lastPulse[channel]==us) return;
  pwm.writeMicroseconds(channel,us);lastPulse[channel]=us;
}
void invaliderSorties() {for(byte i=0;i<6;i++)lastPulse[i]=-1;}
void actualiserSuiviPaupieres() {
  float wanted=tracking ? verticalPosition : 0;
  lidFollow+=constrain(wanted-lidFollow,-.008f,.008f);
}
int valeurVerticale(float value) {
  value=constrain(value,-1.0f,1.0f);
  return Y_CENTRE_US+(int)(value*(value<0 ? Y_CENTRE_US-Y_MIN_US : Y_MAX_US-Y_CENTRE_US));
}
void viserVertical(float value) { verticalCible=constrain(value,-1.0f,1.0f); }
void actualiserVertical() {
  if (!demarre) return;
  if (verticalPosition==verticalCible && verticalVitesse==0) return;
  const float dt=.020f;
  float erreur=verticalCible-verticalPosition;
  float vitesse=min(Y_VMAX,sqrtf(2.0f*Y_ACCEL*fabsf(erreur)));
  if (erreur<0) vitesse=-vitesse;
  verticalVitesse+=constrain(vitesse-verticalVitesse,-Y_ACCEL*dt,Y_ACCEL*dt);
  float pas=verticalVitesse*dt;
  if ((pas>=0 && erreur>=0 && pas>=erreur) || (pas<=0 && erreur<=0 && pas<=erreur)) {
    verticalPosition=verticalCible;verticalVitesse=0;
  } else verticalPosition=constrain(verticalPosition+pas,-1.0f,1.0f);
  ecrireServo(3,valeurVerticale(verticalPosition));
}
bool nombreGaze(const char* start,const char* end,unsigned int &value) {
  if (end<=start || end-start>4 || (*start=='0' && end-start>1)) return false;
  unsigned int n=0;
  for (const char* p=start;p<end;++p) {if (*p<'0'||*p>'9') return false;n=n*10+(*p-'0');}
  if (n>1000) return false;value=n;return true;
}


float positionPaupiere(byte i);
void abandonnerTracking() {
  // Rebase on the actual rendered lids before an expression/quiet hold.
  // No stale follow offset may keep moving after LISTENING has settled.
  if (tracking) {
    for(byte i=1;i<NB;i++)pos[i]=positionPaupiere(i);
    lidFollow=0;
  }
  tracking = false;
  gazeVitesse = 0;
}

void actualiserGaze() {
  if (!tracking || !demarre) return;
  const float dt = 0.020f; // une seule etape bornee, jamais rattraper un retard
  float erreur = gazeCible - pos[0];
  float vitesseVoulue = sqrtf(2.0f * GAZE_ACCEL * fabsf(erreur));
  vitesseVoulue = min(GAZE_VMAX, vitesseVoulue);
  if (erreur < 0) vitesseVoulue = -vitesseVoulue;
  gazeVitesse += constrain(vitesseVoulue - gazeVitesse,
                          -GAZE_ACCEL * dt, GAZE_ACCEL * dt);
  float pas = gazeVitesse * dt;
  if ((pas >= 0 && erreur >= 0 && pas >= erreur) ||
      (pas <= 0 && erreur <= 0 && pas <= erreur)) {
    pos[0] = gazeCible;
    gazeVitesse = 0;
  } else {
    pos[0] = constrain(pos[0] + pas, -1.0f, 1.0f);
  }
}


// Clignement
// 0 = aucun
// 1 = fermeture
// 2 = pause
// 3 = ouverture
byte blinkPhase = 0;
unsigned long pauseBlink = 0;
float retourBlink[NB];

// Planification autonome
unsigned long prochainBlink = 0;
unsigned long prochainRegard = 0;
unsigned long retourCentre = 0;
bool regardExcentre = false;

// Communication serie
char ligne[48];
byte indexLigne = 0;
bool ligneInvalide = false;

// CAL3_V1: enveloppe electrique, PAS des limites mecaniques calibrees.
bool calibration3 = false;
int calibrationUs = 0;
unsigned long calibrationAt = 0, calibrationStart = 0, calibrationMoveAt = 0;
void couperCalibration() {
  lastPulse[3]=-1;
  pwm.setPWM(3, 0, 4096);
  calibration3 = false;
}
void surveillerCalibration() {
  if (calibration3 && (millis()-calibrationAt >= 2000UL || millis()-calibrationStart >= 1800000UL))
    couperCalibration();
}
bool lireCalibrationUs(const char* arg, int &value) {
  if (!*arg || *arg=='0') return false;
  unsigned int n=0;
  for (const char* p=arg; *p; ++p) {
    if (*p<'0' || *p>'9' || n>2500) return false;
    n=n*10+(*p-'0');
  }
  if (n<500 || n>2500) return false;
  value=n; return true;
}

// =======================================
// CONVERSION EN MICROSECONDES
// =======================================

int valeurServo(byte i, float v) {

  // Servo 0 : mouvement horizontal
  if (i == 0) {
    v = constrain(v, -1.0f, 1.0f);

    if (v < 0) {
      return CENTRE_X +
        (int)(v * (CENTRE_X - MIN_US[0]));
    }

    return CENTRE_X +
      (int)(v * (MAX_US[0] - CENTRE_X));
  }

  // Servos des paupieres
  v = constrain(v, MARGE, 1.0f - MARGE);

  if (!OUVRE_PLUS[i]) {
    v = 1.0f - v;
  }

  return MIN_US[i] +
    (int)((MAX_US[i] - MIN_US[i]) * v);
}

float positionPaupiere(byte i) {
  if (i==0) return pos[0];
  // Le clignement garde sa fermeture complete ; la reouverture retrouve le Y
  // actuel et jamais une ancienne pose memorisee au debut du clignement.
  float ouverture=constrain((pos[i]-MARGE)/(REPOS-MARGE),0.0f,1.0f);
  return constrain(pos[i]+LID_Y_GAIN[i]*lidFollow*ouverture,MARGE,1.0f-MARGE);
}
void appliquer() {
  for (byte i=0;i<NB;i++) ecrireServo(CANAL[i],valeurServo(i,positionPaupiere(i)));
}

// LIDCAL_100_V1: temporary group test, normal calibrations NEVER changed.
// Only channels 1,2,4,5; STOP required, 2 s dead-man, 30 s hard limit.
bool lidCalActive=false;
int lidCalCurrent[NB],lidCalTarget[NB];
unsigned int lidCalExtension=0;
unsigned long lidCalAt=0,lidCalStart=0,lidCalFrame=0,lidCalMove=0;
int ouvertureTest(byte i,unsigned int extension) {
  return valeurServo(i,1.0f-MARGE)+(OUVRE_PLUS[i] ? (int)extension : -(int)extension);
}
void couperLidCal() {
  if (lidCalActive) for(byte i=1;i<NB;i++)pwm.setPWM(CANAL[i],0,4096);
  lidCalActive=false;
  invaliderSorties();
}
void actualiserLidCal() {
  if (!lidCalActive) return;
  unsigned long now=millis();
  if (now-lidCalAt>=2000UL || now-lidCalStart>=30000UL) {couperLidCal();return;}
  if (now-lidCalFrame<20UL) return;
  lidCalFrame=now;
  for(byte i=1;i<NB;i++) {
    lidCalCurrent[i]+=constrain(lidCalTarget[i]-lidCalCurrent[i],-2,2);
    ecrireServo(CANAL[i],lidCalCurrent[i]);
  }
}
void commandeLidCal(char* cmd) {
  if (strcmp(cmd,"LIDCAL:CAPS")==0) {Serial.println(F("OK:LIDCAL:BOUNDED_100_V1"));return;}
  if (strcmp(cmd,"LIDCAL:BEGIN")==0) {
    if (demarre || calibration3 || lidCalActive) {Serial.println(F("ERR:CAL_MODE"));return;}
    lidCalActive=true;lidCalStart=lidCalAt=lidCalFrame=lidCalMove=millis();lidCalExtension=0;
    invaliderSorties();
    for(byte i=1;i<NB;i++) {
      lidCalCurrent[i]=lidCalTarget[i]=valeurServo(i,REPOS);
      ecrireServo(CANAL[i],lidCalCurrent[i]);
    }
  } else {
    if (!lidCalActive) {Serial.println(F("ERR:CAL_INACTIVE"));return;}
    if (strcmp(cmd,"LIDCAL:KEEP")==0) {}
    else if (strcmp(cmd,"LIDCAL:REST")==0) {
      for(byte i=1;i<NB;i++)lidCalTarget[i]=valeurServo(i,REPOS);
      lidCalExtension=0;
    } else if (strncmp(cmd,"LIDCAL:OPEN:",12)==0) {
      unsigned int n=0;
      if (!nombreGaze(cmd+12,cmd+strlen(cmd),n) || n>100) {Serial.println(F("ERR:CAL_ARG"));return;}
      if (abs((int)n-(int)lidCalExtension)>10 || (n!=lidCalExtension && millis()-lidCalMove<100UL)) {
        Serial.println(F("ERR:CAL_STEP"));return;
      }
      for(byte i=1;i<NB;i++)lidCalTarget[i]=ouvertureTest(i,n);
      lidCalExtension=n;lidCalMove=millis();
    } else {Serial.println(F("ERR:CAL_ARG"));return;}
    lidCalAt=millis();
  }
  Serial.print(F("OK:"));Serial.println(cmd);
}

// =======================================
// MOTEUR DE MOUVEMENT NON BLOQUANT
// =======================================

void lancerMouvement(
  float x,
  float supG,
  float infG,
  float supD,
  float infD,
  unsigned long duree
) {
  if (!demarre) return;

  float valeurs[NB] = {
    x, supG, infG, supD, infD
  };

  for (byte i = 0; i < NB; i++) {
    depart[i] = pos[i];
    cible[i] = valeurs[i];
  }

  cible[0] = constrain(
    cible[0], -1.0f, 1.0f
  );

  for (byte i = 1; i < NB; i++) {
    cible[i] = constrain(
      cible[i], MARGE, 1.0f - MARGE
    );
  }

  debutMvt = millis();
  dureeMvt = max(1UL, duree);
  mouvementActif = true;
}

void actualiserMouvement() {
  if (!mouvementActif) return;

  unsigned long ecoule = millis() - debutMvt;

  float t = (float)ecoule / dureeMvt;
  t = constrain(t, 0.0f, 1.0f);

  // Acceleration et ralentissement
  float douceur = t * t * (3.0f - 2.0f * t);

  for (byte i = tracking ? 1 : 0; i < NB; i++) {
    pos[i] = depart[i] +
      (cible[i] - depart[i]) * douceur;
  }

  appliquer();

  if (t >= 1.0f) {
    mouvementActif = false;
  }
}

// =======================================
// EXPRESSIONS
// =======================================

void neutre() {
  viserVertical(0);
  lancerMouvement(
    0, .65, .65, .65, .65, 650
  );
}

void surpris() {
  viserVertical(.15f);
  lancerMouvement(
    0, .85, .85, .85, .85, 300
  );
}

void heureux() {
  viserVertical(.15f);
  lancerMouvement(
    0, .72, .55, .72, .55, 450
  );
}

void fatigue() {
  viserVertical(-.25f);
  lancerMouvement(
    0, .35, .35, .35, .35, 1100
  );
}

void curieux() {
  viserVertical(.2f);
  lancerMouvement(
    .35, .82, .35, .82, .35, 650
  );
}

void ecoute() {
  // Immobiliser Y avant ouverture du micro ; pas de recentrage bruyant.
  verticalCible=verticalPosition;verticalVitesse=0;
  lancerMouvement(
    0, .75, .68, .75, .68, 500
  );
}

void regardGauche() {
  viserVertical(0);
  lancerMouvement(
    -.75, .68, .65, .68, .65, 650
  );
}

void regardDroite() {
  viserVertical(0);
  lancerMouvement(
    .75, .68, .65, .68, .65, 650
  );
}

void regardHaut() {
  viserVertical(.5f);
  lancerMouvement(
    0, .82, .35, .82, .35, 550
  );
}

void regardBas() {
  viserVertical(-.5f);
  lancerMouvement(
    0, .35, .82, .35, .82, 550
  );
}

// =======================================
// CLIGNEMENT
// =======================================

void cligner() {
  if (!demarre || blinkPhase != 0) return;

  for (byte i = 0; i < NB; i++) {
    retourBlink[i] =
      mouvementActif ? cible[i] : pos[i];
  }

  blinkPhase = 1;

  // Conserver le regard horizontal
  lancerMouvement(
    pos[0], .15, .15, .15, .15, 160
  );
}

void actualiserBlink() {
  if (blinkPhase == 0) return;

  if (blinkPhase == 1 && !mouvementActif) {
    blinkPhase = 2;
    pauseBlink = millis();
  }

  if (blinkPhase == 2 &&
      millis() - pauseBlink >= 70) {

    blinkPhase = 3;

    lancerMouvement(
      retourBlink[0],
      retourBlink[1],
      retourBlink[2],
      retourBlink[3],
      retourBlink[4],
      250
    );
  }

  if (blinkPhase == 3 && !mouvementActif) {
    blinkPhase = 0;
  }
}

// =======================================
// MODE AUTONOME
// =======================================

void planifier() {
  prochainBlink = millis() +
    random(3000, 7500);

  prochainRegard = millis() +
    random(3500, 8500);
}

void actualiserIdle() {
  if ((!idle && !tracking) || !demarre) return;

  unsigned long maintenant = millis();

  // Clignements naturels
  if (blinkPhase == 0 &&
      (long)(maintenant - prochainBlink) >= 0) {

    cligner();

    prochainBlink = maintenant +
      random(3000, 7500);
  }

  if (tracking) return; // blink actif, regard autonome suspendu

  // Ne pas changer le regard pendant un blink
  if (blinkPhase != 0) return;

  // Retour au centre apres observation
  if (regardExcentre &&
      (long)(maintenant - retourCentre) >= 0 &&
      !mouvementActif) {

    neutre();
    regardExcentre = false;

    prochainRegard = maintenant +
      random(2500, 6000);

    return;
  }

  if (regardExcentre || mouvementActif) return;

  if ((long)(maintenant - prochainRegard) >= 0) {

    byte choix = random(0, 7);

    switch (choix) {
      case 0:
      case 1:
        regardGauche();
        break;

      case 2:
      case 3:
        regardDroite();
        break;

      case 4:
        regardHaut();
        break;

      case 5:
        regardBas();
        break;

      case 6:
        curieux();
        break;
    }

    regardExcentre = true;

    // Duree d'observation
    retourCentre = maintenant +
      random(1400, 3300);
  }
}

// =======================================
// MODES ET SECURITE
// =======================================

void stopServos() {
  couperLidCal();
  lidFollow=0;invaliderSorties();
  verticalVitesse=0;verticalCible=verticalPosition;
  couperCalibration();
  abandonnerTracking();
  demarre = false;
  idle = false;
  mouvementActif = false;
  blinkPhase = 0;
  regardExcentre = false;

  for (byte i = 0; i < NB; i++) {
    pwm.setPWM(CANAL[i], 0, 4096);
  }

  Serial.println(F("OK:STOP"));
}

void demarrer() {
  lidFollow=0;invaliderSorties();
  verticalPosition=verticalCible=verticalVitesse=0;
  abandonnerTracking();
  // Position initiale inconnue :
  // premier positionnement direct au neutre
  pos[0] = 0;

  for (byte i = 1; i < NB; i++) {
    pos[i] = REPOS;
  }

  demarre = true;
  idle = true;
  mouvementActif = false;
  blinkPhase = 0;
  regardExcentre = false;

  appliquer();
  ecrireServo(3,Y_CENTRE_US);
  planifier();

  Serial.println(F("OK:IDLE"));
}

// =======================================
// COMMANDES SERIE
// =======================================

void traiter(char* cmd) {
  actualiserLidCal();
  if (strncmp(cmd,"LIDCAL:",7)==0) {commandeLidCal(cmd);return;}
  if (lidCalActive && strcmp(cmd,"STOP") && strcmp(cmd,"STATUS") && strcmp(cmd,"CAPS") && strcmp(cmd,"VERSION")) {
    Serial.println(F("ERR:CAL_MODE"));return;
  }
  surveillerCalibration();
  if (strncmp(cmd, "CAL3:", 5)==0) {
    if (strcmp(cmd,"CAL3:KEEP")==0) {
      if (!calibration3) { Serial.println(F("ERR:CAL_INACTIVE")); return; }
      calibrationAt=millis(); Serial.println(F("OK:CAL3:KEEP")); return;
    }
    bool begin=strncmp(cmd,"CAL3:BEGIN:",11)==0;
    bool set=strncmp(cmd,"CAL3:SET:",9)==0;
    int us=0;
    if ((!begin && !set) || !lireCalibrationUs(cmd+(begin?11:9),us)) {
      Serial.println(F("ERR:CAL_ARG")); return;
    }
    if (begin) {
      if (demarre || calibration3) { Serial.println(F("ERR:CAL_MODE")); return; }
      // L'operateur a choisi la premiere impulsion, servo desaccouple.
      calibration3=true; calibrationStart=millis();
    } else {
      if (!calibration3) { Serial.println(F("ERR:CAL_INACTIVE")); return; }
      if (abs(us-calibrationUs)>10 || millis()-calibrationMoveAt<100UL) {
        Serial.println(F("ERR:CAL_STEP")); return;
      }
    }
    calibrationUs=us; calibrationAt=millis(); calibrationMoveAt=millis();
    pwm.writeMicroseconds(3,us);
    Serial.print(F("OK:")); Serial.println(cmd); return;
  }
  if (calibration3 && strcmp(cmd,"STOP")!=0 && strcmp(cmd,"STATUS")!=0 &&
      strcmp(cmd,"CAPS")!=0 && strcmp(cmd,"VERSION")!=0) {
    Serial.println(F("ERR:CAL_MODE")); return;
  }

  if (strcmp(cmd, "CAPS") == 0) {
    Serial.println(F("OK:CAPS:GAZE_X_V1,GAZE_XY_V1,CAL3_V1"));
    return;
  }
  if (strcmp(cmd, "VERSION") == 0) {
    Serial.println(F("VOLP-E EYES V0.11"));
    return;
  }
  if (strncmp(cmd,"GAZE:XY:",8)==0) {
    const char* first=cmd+8;const char* separator=strchr(first,':');
    unsigned int x=0,y=0;
    if (!separator || !nombreGaze(first,separator,x) || !nombreGaze(separator+1,cmd+strlen(cmd),y)) {
      Serial.println(F("ERR:ARG"));return;
    }
    if (!demarre) {Serial.println(F("ERR:NOT_STARTED"));return;}
    if (!tracking) {Serial.println(F("ERR:MODE"));return;}
    gazeCible=x/500.0f-1.0f;viserVertical(y/500.0f-1.0f);dernierGaze=millis();
    Serial.print(F("OK:"));Serial.println(cmd);return;
  }
  // Valider sans toucher a aucun etat, meme en STOP.
  if (strncmp(cmd, "GAZE:", 5) == 0) {
    if (strncmp(cmd, "GAZE:X:", 7) != 0) {
      Serial.println(F("ERR:ARG")); return;
    }
    const char* arg = cmd + 7;
    if (!*arg || (arg[0] == '0' && arg[1] != 0)) {
      Serial.println(F("ERR:ARG")); return;
    }
    unsigned int n = 0;
    for (const char* p = arg; *p; ++p) {
      if (*p < '0' || *p > '9') { Serial.println(F("ERR:ARG")); return; }
      if (n > 1000) { Serial.println(F("ERR:RANGE")); return; }
      n = n * 10 + (*p - '0');
    }
    if (n > 1000) { Serial.println(F("ERR:RANGE")); return; }
    if (!demarre) { Serial.println(F("ERR:NOT_STARTED")); return; }
    if (!tracking) { Serial.println(F("ERR:MODE")); return; }
    gazeCible = n / 500.0f - 1.0f;
    dernierGaze = millis(); // une cible identique renouvelle seulement le bail
    Serial.print(F("OK:GAZE:X:")); Serial.println(n);
    return;
  }


  if (strcmp(cmd, "STOP") == 0) {
    stopServos();
    return;
  }

  if (strcmp(cmd, "START") == 0) {
    demarrer();
    return;
  }

  if (strcmp(cmd, "STATUS") == 0) {
    Serial.print(F("STATUS:"));

    if (calibration3 || lidCalActive) { Serial.println(F("CALIBRATION")); }
    else if (!demarre) {
      Serial.println(F("STOP"));
    }
    else if (tracking) {
      Serial.println(F("TRACKING"));
    }
    else if (idle) {
      Serial.println(F("IDLE"));
    }
    else {
      Serial.println(F("INTERACTION"));
    }
    return;
  }

  if (!demarre) {
    Serial.println(F("ERR:NOT_STARTED"));
    return;
  }

  if (strcmp(cmd, "MODE:TRACKING") == 0) {
    if (!tracking) {
      gazeCible = pos[0]; gazeVitesse = 0;
      verticalCible=verticalPosition;verticalVitesse=0;
      tracking = true; idle = false; regardExcentre = false;
      // A completed emotional pose is temporary: return smoothly to the
      // tracking baseline. Preserve an already closing blink until reopening.
      if (blinkPhase==0) lancerMouvement(pos[0],REPOS,REPOS,REPOS,REPOS,650);
      else for(byte i=1;i<NB;i++)retourBlink[i]=REPOS;
    }
    dernierGaze = millis();
    Serial.println(F("OK:TRACKING")); return;
  }

  if (strcmp(cmd, "MODE:IDLE") == 0) {
    abandonnerTracking();
    blinkPhase = 0;
    idle = true;
    regardExcentre = false;
    neutre();
    planifier();

    Serial.println(F("OK:IDLE"));
    return;
  }

  if (strcmp(cmd, "MODE:INTERACTION") == 0) {
    abandonnerTracking();
    mouvementActif = false;
    blinkPhase = 0;
    idle = false;
    regardExcentre = false;

    Serial.println(F("OK:INTERACTION"));
    return;
  }

  if (strcmp(cmd, "BLINK") == 0) {
    cligner();
    Serial.println(F("OK:BLINK"));
    return;
  }

  if (strncmp(cmd, "EXPR:", 5) == 0) {
    const char* e = cmd + 5;
    if (strcmp(e,"HAPPY") && strcmp(e,"SURPRISED") && strcmp(e,"CURIOUS") &&
        strcmp(e,"TIRED") && strcmp(e,"LISTENING") && strcmp(e,"NEUTRAL") &&
        strcmp(e,"UP") && strcmp(e,"DOWN")) {
      Serial.println(F("ERR:EXPRESSION")); return;
    }
    abandonnerTracking();
    blinkPhase = 0;
    idle = false;
    regardExcentre = false;

    const char* expr = cmd + 5;

    if (strcmp(expr, "HAPPY") == 0)
      heureux();
    else if (strcmp(expr, "SURPRISED") == 0)
      surpris();
    else if (strcmp(expr, "CURIOUS") == 0)
      curieux();
    else if (strcmp(expr, "TIRED") == 0)
      fatigue();
    else if (strcmp(expr, "LISTENING") == 0)
      ecoute();
    else if (strcmp(expr, "NEUTRAL") == 0)
      neutre();
    else if (strcmp(expr, "UP") == 0)
      regardHaut();
    else if (strcmp(expr, "DOWN") == 0)
      regardBas();
    else {
      Serial.println(F("ERR:EXPRESSION"));
      return;
    }

    Serial.println(F("OK:EXPR"));
    return;
  }

  if (strncmp(cmd, "LOOK:", 5) == 0) {
    const char* d = cmd + 5;
    if (strcmp(d,"LEFT") && strcmp(d,"RIGHT") && strcmp(d,"CENTER") && strcmp(d,"UP") && strcmp(d,"DOWN")) {
      Serial.println(F("ERR:DIRECTION")); return;
    }
    abandonnerTracking();
    blinkPhase = 0;
    idle = false;
    regardExcentre = false;

    const char* dir = cmd + 5;

    if (strcmp(dir, "LEFT") == 0)
      regardGauche();
    else if (strcmp(dir, "RIGHT") == 0)
      regardDroite();
    else if (strcmp(dir,"UP")==0)
      regardHaut();
    else if (strcmp(dir,"DOWN")==0)
      regardBas();
    else if (strcmp(dir, "CENTER") == 0)
      neutre();
    else {
      Serial.println(F("ERR:DIRECTION"));
      return;
    }

    Serial.println(F("OK:LOOK"));
    return;
  }

  Serial.println(F("ERR:UNKNOWN_COMMAND"));
}

void lireSerie() {
  while (Serial.available()) {
    char c = Serial.read();

    if (c == '\n') {
      if (!ligneInvalide && indexLigne > 0) {
        ligne[indexLigne] = '\0';
        traiter(ligne);
      }

      indexLigne = 0;
      ligneInvalide = false;
    }
    else if (c != '\r') {
      if (!ligneInvalide &&
          indexLigne < sizeof(ligne) - 1) {

        ligne[indexLigne++] =
          toupper((unsigned char)c);
      }
      else {
        ligneInvalide = true;
      }
    }
  }
}

// =======================================
// SETUP
// =======================================

void setup() {
  Serial.begin(9600);
  Wire.begin();

  pwm.begin();
  pwm.setPWMFreq(50);

  randomSeed(analogRead(A0));

  // Desactiver seulement les sorties utilisees.
  // Les six sorties restent coupees jusqu'a START ou calibration explicite.
  couperCalibration();
  for (byte i = 0; i < NB; i++) {
    pwm.setPWM(CANAL[i], 0, 4096);
  }

  Serial.println(F("VOLP-E EYES V0.11"));
  Serial.println(F("AUTONOMOUS LIFE ENGINE"));
  Serial.println(F("Envoyer START"));
}

// =======================================
// LOOP
// =======================================

void loop() {
  actualiserLidCal();
  surveillerCalibration();
  // Priorite aux instructions serie
  lireSerie();

  if (!demarre) return;

  unsigned long maintenant = millis();
  if (tracking && maintenant - dernierGaze >= GAZE_BAIL_MS) {
    abandonnerTracking(); idle = true; blinkPhase = 0;
    regardExcentre = false; neutre(); planifier();
  }

  // Actualisation environ 50 Hz
  if (maintenant - derniereFrame >= 20) {
    derniereFrame = maintenant;

    actualiserVertical();
    actualiserGaze();
    actualiserSuiviPaupieres();
    actualiserMouvement();
    appliquer();
    actualiserBlink();
  }

  actualiserIdle();
}
