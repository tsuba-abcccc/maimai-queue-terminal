import org.jetbrains.kotlin.gradle.dsl.JvmTarget

// The data layer of the player app (移动端): the server's player interfaces, the rules of what a
// player may do with a registration, and the texts that go with them. Pure Kotlin, so that it
// is tested on the JVM and could be shared with another platform later.
plugins {
    alias(libs.plugins.kotlin.jvm)
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_11)
    }
}

java {
    sourceCompatibility = JavaVersion.VERSION_11
    targetCompatibility = JavaVersion.VERSION_11
}

dependencies {
    // Android brings org.json itself; on the JVM the tests bring the library.
    compileOnly(libs.json)
    testImplementation(libs.json)
    testImplementation(libs.junit)
}
