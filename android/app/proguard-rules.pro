# JSch работает через отражение/провайдеры — не обрезаем.
-keep class com.jcraft.jsch.** { *; }
-dontwarn com.jcraft.jsch.**
-keep class org.bouncycastle.** { *; }
-dontwarn org.bouncycastle.**

# Модели данных разбираются вручную, сериализации нет.
-keepattributes *Annotation*, InnerClasses, Signature
