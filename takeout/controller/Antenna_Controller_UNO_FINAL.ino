#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <AccelStepper.h>
// --- PIN CONFIGURATION (UNO) ---
#define AZ_CLK 2
#define AZ_DT 4
#define AZ_SW 5
#define AZ_PUL 8
#define AZ_DIR 9
#define AZ_ENA 12
// --- SYSTEM TUNING ---
const long AzPulsPerTurn = 6400;
float stepsPerDegree = (float)AzPulsPerTurn / 360.0;
// Initialize Driver & LCD
AccelStepper AzStepper(1, AZ_PUL, AZ_DIR);
LiquidCrystal_I2C lcd(0x27, 16, 2);
// Variables
float targetAzAngle = 0.0;
long targetAzPos = 0;
float currentAzAngle = 0.0;
int lastAzClk;
unsigned long lastScreenUpdate = 0;
unsigned long lastEncoderClick = 0;
// Sweep Mode Variables
bool isSweeping = false;
int sweepDirection = 1;
long sweepMin = 0;
long sweepMax = 180 * stepsPerDegree;
// --- UI VARIABLES ---
bool fastMode = false;
float stepSize = 1.0;
unsigned long buttonPressTime = 0;
bool buttonPressed = false;
bool longPressHandled = false;
// Custom character for a checkmark
byte checkmark[8] = {
    0b00000, 0b00001, 0b00011, 0b10110,
    0b11100, 0b01000, 0b00000, 0b00000
};
void setup() {
    Serial.begin(115200);
    // Basic Hardware Init
    Wire.begin();
    pinMode(AZ_CLK, INPUT);
    pinMode(AZ_DT, INPUT);
    pinMode(AZ_SW, INPUT_PULLUP);
    pinMode(AZ_ENA, OUTPUT);
    digitalWrite(AZ_ENA, LOW);
    AzStepper.setMaxSpeed(600);
    AzStepper.setAcceleration(200);
    // Initialize LCD after Wire.begin
    lcd.init();
    lcd.backlight();
    lcd.createChar(0, checkmark);
    // --- RUN VERBOSE ELECTRICAL DIAGNOSTICS ---
    runDiagnostics();
    lastAzClk = digitalRead(AZ_CLK);
    // Initialize Position
    AzStepper.setCurrentPosition(0);
    targetAzAngle = 0.0;
    targetAzPos = 0;
    Serial.println("==================================================");
    Serial.println("READY. Commands: G<angle>, +<angle>, -<angle>, SWEEP <ang1> <ang2>, STOP");
    Serial.println("==================================================");
}
void loop() {
    AzStepper.run();
    readEncoder();
    checkButton();
    checkSerialCommands();
    handleSweeping();
    if (millis() - lastScreenUpdate > 200) {
        updateDisplay();
        lastScreenUpdate = millis();
    }
}
// --- ELECTRICAL DIAGNOSTICS ENGINE ---
void runDiagnostics() {
    Serial.println("\n==================================================");
    Serial.println(" SYSTEM BOOT SEQUENCE ");
    Serial.println("==================================================");
    lcd.setCursor(0, 0);
    lcd.print("SYSTEM BOOTING..");
    delay(500);
    // 1. TEST I2C BUS (LCD Communication)
    Serial.print("[TEST] Checking I2C Bus (LCD)... ");
    Wire.beginTransmission(0x27);
    byte i2cError = Wire.endTransmission();
    if (i2cError != 0) {
        Serial.println(" [FAIL]");
        Serial.println(">>> CRITICAL FAULT: I2C LCD Disconnected or wrong address!");
        while(true); // Halt completely
    }
    Serial.println(" [OK]");
    // 2. TEST ENCODER WIRING
    Serial.print("[TEST] Checking Encoder Wires... ");
    lcd.setCursor(0, 1);
    lcd.print("Testing Enc... ");
    delay(500);
    // Most encoders have internal pullups so CLK and DT should be HIGH at rest.
    // If any pin is LOW without being touched, there is a physical short.
    if (digitalRead(AZ_SW) == LOW || digitalRead(AZ_CLK) == LOW || digitalRead(AZ_DT) == LOW) {
        Serial.println(" [FAIL]");
        Serial.println(">>> FAULT: Encoder wiring is shorted to ground or button is stuck.");
        while(true) {
            lcd.setCursor(0, 0); lcd.print("SYSTEM HALTED! ");
            lcd.setCursor(0, 1); lcd.print("ERR: ENC SHORT ");
            delay(500); lcd.clear(); delay(500); // Flash error
        }
    }
    Serial.println(" [OK]");
    // System OK
    Serial.print("[INFO] Motor Status............. ");
    Serial.println(" [IDLE]");
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("ALL SYSTEMS GO ");
    lcd.write(0); // Print checkmark
    Serial.println("--------------------------------------------------");
    Serial.println(" DIAGNOSTICS PASSED. ALL SYSTEMS GO. ");
    Serial.println("--------------------------------------------------");
    delay(1500);
    lcd.clear();
}
void checkButton() {
    int btnState = digitalRead(AZ_SW);
    if (btnState == LOW && !buttonPressed) {
        buttonPressed = true;
        buttonPressTime = millis();
        longPressHandled = false;
    }
    if (btnState == LOW && buttonPressed && !longPressHandled) {
        if (millis() - buttonPressTime > 1000) {
            isSweeping = false;
            targetAzAngle = 0.0;
            targetAzPos = 0;
            AzStepper.moveTo(targetAzPos);
            longPressHandled = true;
            Serial.println("[CMD] Long Press detected: Driving Motor to Home (0.0°)");
        }
    }
    if (btnState == HIGH && buttonPressed) {
        buttonPressed = false;
        if (!longPressHandled && (millis() - buttonPressTime > 50)) {
            fastMode = !fastMode;
            if (fastMode) {
                stepSize = 10.0;
                Serial.println("[UI] Mode Change: FAST (10 deg/click)");
            } else {
                stepSize = 1.0;
                Serial.println("[UI] Mode Change: FINE (1 deg/click)");
            }
        }
    }
}
void readEncoder() {
    int azClk = digitalRead(AZ_CLK);
    if (azClk != lastAzClk && azClk == LOW) {
        if (millis() - lastEncoderClick > 10) {
            isSweeping = false;
            if (digitalRead(AZ_DT) != azClk) {
                targetAzAngle += stepSize;
            } else {
                targetAzAngle -= stepSize;
            }
            if (abs(targetAzAngle) < 0.01) {
                targetAzAngle = 0.0;
            }
            targetAzPos = round(targetAzAngle * stepsPerDegree);
            AzStepper.moveTo(targetAzPos);
            lastEncoderClick = millis();
        }
    }
    lastAzClk = azClk;
}
void checkSerialCommands() {
    if (Serial.available() > 0) {
        String cmd = Serial.readStringUntil('\n');
        cmd.trim();
        cmd.toUpperCase();
        if (cmd.startsWith("G")) {
            isSweeping = false;
            String angleStr = cmd.substring(1);
            targetAzAngle = angleStr.toFloat();
            targetAzPos = round(targetAzAngle * stepsPerDegree);
            AzStepper.moveTo(targetAzPos);
            Serial.print("[CMD] Absolute Move to: "); Serial.print(targetAzAngle); Serial.println("°");
        }
        else if (cmd.startsWith("+") || cmd.startsWith("-")) {
            isSweeping = false;
            float relativeAngle = cmd.toFloat();
            targetAzAngle += relativeAngle;
            if (abs(targetAzAngle) < 0.01) targetAzAngle = 0.0;
            targetAzPos = round(targetAzAngle * stepsPerDegree);
            AzStepper.moveTo(targetAzPos);
            Serial.print("[CMD] Relative Move by: "); Serial.print(relativeAngle); Serial.println("°");
        }
        else if (cmd.startsWith("SWEEP")) {
            isSweeping = true;
            int firstSpace = cmd.indexOf(' ');
            if (firstSpace > 0) {
                int secondSpace = cmd.indexOf(' ', firstSpace + 1);
                if (secondSpace > 0) {
                    float ang1 = cmd.substring(firstSpace + 1, secondSpace).toFloat();
                    float ang2 = cmd.substring(secondSpace + 1).toFloat();
                    sweepMin = min(ang1, ang2) * stepsPerDegree;
                    sweepMax = max(ang1, ang2) * stepsPerDegree;
                    if (AzStepper.currentPosition() > sweepMax) targetAzPos = sweepMax;
                    else targetAzPos = sweepMin;
                    AzStepper.moveTo(targetAzPos);
                }
            }
            Serial.print("[CMD] Sweeping Mode ACTIVE. Range: ");
            Serial.print(sweepMin / stepsPerDegree);
            Serial.print("° to ");
            Serial.print(sweepMax / stepsPerDegree);
            Serial.println("°");
        }
        else if (cmd == "STOP") {
            isSweeping = false;
            targetAzPos = AzStepper.currentPosition();
            targetAzAngle = targetAzPos / stepsPerDegree;
            AzStepper.moveTo(targetAzPos);
            Serial.println("[CMD] STOP received. Motor halted.");
        }
    }
}
void handleSweeping() {
    if (isSweeping) {
        if (AzStepper.distanceToGo() == 0) {
            if (sweepDirection == 1) {
                targetAzPos = sweepMax;
                targetAzAngle = sweepMax / stepsPerDegree;
                AzStepper.moveTo(targetAzPos);
                sweepDirection = -1;
            } else {
                targetAzPos = sweepMin;
                targetAzAngle = sweepMin / stepsPerDegree;
                AzStepper.moveTo(targetAzPos);
                sweepDirection = 1;
            }
        }
    }
}
void updateDisplay() {
    currentAzAngle = AzStepper.currentPosition() / stepsPerDegree;
    if (abs(currentAzAngle) < 0.05) currentAzAngle = 0.0;
    lcd.setCursor(0, 0);
    if (isSweeping) {
        lcd.print("SWEEP ");
        lcd.print(sweepMin / stepsPerDegree, 0);
        lcd.print((char)223);
        lcd.print("-");
        lcd.print(sweepMax / stepsPerDegree, 0);
        lcd.print((char)223);
        lcd.print(" ");
    } else {
        lcd.print("AZ T:");
        lcd.print(targetAzAngle, 1);
        lcd.print((char)223);
        if (fastMode) lcd.print(" [FST] ");
        else lcd.print(" [FIN] ");
    }
    lcd.setCursor(0, 1);
    lcd.print("AZ A:");
    lcd.print(currentAzAngle, 1);
    lcd.print((char)223);
    lcd.print(" ");
}
