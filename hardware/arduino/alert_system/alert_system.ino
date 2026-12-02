// AgroAIoT — Local alert prototype
// Soil moisture + LED + optional active buzzer

const int soilPin = A0;
const int ledPin = 13;
const int buzzerPin = 8;
const int dryThreshold = 30;

void setup() {
  pinMode(ledPin, OUTPUT);
  pinMode(buzzerPin, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  int raw = analogRead(soilPin);
  int moisture = map(raw, 850, 350, 0, 100);
  moisture = constrain(moisture, 0, 100);

  if (moisture < dryThreshold) {
    digitalWrite(ledPin, HIGH);
    tone(buzzerPin, 1600, 250);
    Serial.println("ALERT:SOIL_DRY");
  } else {
    digitalWrite(ledPin, LOW);
    noTone(buzzerPin);
    Serial.println("ALERT:NORMAL");
  }

  delay(2000);
}
