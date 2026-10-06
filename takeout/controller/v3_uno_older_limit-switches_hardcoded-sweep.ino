#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <AccelStepper.h>
// --- PIN CONFIGURATION (UNO) ---
#define AZ_CLK  2
#define AZ_DT   4
#define AZ_SW   5
#define AZ_PUL  8
#define AZ_DIR  9
#define AZ_ENA  12
#define AZ_LIMIT_LOW  A3
#define AZ_LIMIT_HIGH A2
// --- SYSTEM TUNING ---
// 6400 based on your TB6600 Dip Switches (OFF, OFF, OFF)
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
float stepSize = 1.0;  // 1 degree fine, 10 degree fast
unsigned long buttonPressTime = 0;
bool buttonPressed = false;
bool longPressHandled = false;
void setup() {
    Serial.begin(115200);
    // LCD Setup
    lcd.init();
    lcd.backlight();
    lcd.setCursor(0, 0);
    lcd.print("SYSTEM ONLINE");
    delay(1000);
    lcd.clear();
    // Motor Setup
    pinMode(AZ_ENA, OUTPUT);
    digitalWrite(AZ_ENA, LOW);
    AzStepper.setMaxSpeed(600);
    AzStepper.setAcceleration(200);
    // Inputs
    pinMode(AZ_CLK, INPUT);
    pinMode(AZ_DT, INPUT);
    pinMode(AZ_SW, INPUT_PULLUP);
    pinMode(AZ_LIMIT_LOW, INPUT_PULLUP);
    pinMode(AZ_LIMIT_HIGH, INPUT_PULLUP);
    lastAzClk = digitalRead(AZ_CLK);
    // Initialize Position
    AzStepper.setCurrentPosition(0);
    targetAzAngle = 0.0;
    targetAzPos = 0;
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
            Serial.println("Long Press: Returning to Home.");
        }
    }
    if (btnState == HIGH && buttonPressed) {
        buttonPressed = false;
        if (!longPressHandled && (millis() - buttonPressTime > 50)) {
            fastMode = !fastMode;
            if (fastMode) {
                stepSize = 10.0;
                Serial.println("Mode: FAST (10 deg/click)");
            } else {
                stepSize = 1.0;
                Serial.println("Mode: FINE (1 deg/click)");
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
            Serial.print("Absolute Move: "); Serial.println(targetAzAngle);
        }
        else if (cmd.startsWith("+") || cmd.startsWith("-")) {
            isSweeping = false;
            float relativeAngle = cmd.toFloat();
            targetAzAngle += relativeAngle;
            if (abs(targetAzAngle) < 0.01) {
                targetAzAngle = 0.0;
            }
            targetAzPos = round(targetAzAngle * stepsPerDegree);
            AzStepper.moveTo(targetAzPos);
            Serial.print("Relative Move: "); Serial.println(relativeAngle);
        }
        else if (cmd == "SWEEP") {
            isSweeping = true;
        }
        else if (cmd == "STOP") {
            isSweeping = false;
            targetAzPos = AzStepper.currentPosition();
            targetAzAngle = targetAzPos / stepsPerDegree;
            AzStepper.moveTo(targetAzPos);
        }
    }
}
void handleSweeping() {
    if (isSweeping) {
        if (AzStepper.distanceToGo() == 0) {
            if (sweepDirection == 1) {
                targetAzPos = sweepMax;
                targetAzAngle = 180.0;
                AzStepper.moveTo(targetAzPos);
                sweepDirection = -1;
            } else {
                targetAzPos = sweepMin;
                targetAzAngle = 0.0;
                AzStepper.moveTo(targetAzPos);
                sweepDirection = 1;
            }
        }
    }
}
void updateDisplay() {
    currentAzAngle = AzStepper.currentPosition() / stepsPerDegree;
    if (abs(currentAzAngle) < 0.05) {
        currentAzAngle = 0.0;
    }
    lcd.setCursor(0, 0);
    if (isSweeping) {
        lcd.print("AZ Mode: SWEEP  ");
    } else {
        lcd.print("AZ T:");
        lcd.print(targetAzAngle, 1);
        lcd.print((char)223);
        if (fastMode) {
            lcd.print(" [FST]  ");
        } else {
            lcd.print(" [FIN]  ");
        }
    }
    lcd.setCursor(0, 1);
    lcd.print("AZ A:");
    lcd.print(currentAzAngle, 1);
    lcd.print((char)223);
    lcd.print("        ");
}
