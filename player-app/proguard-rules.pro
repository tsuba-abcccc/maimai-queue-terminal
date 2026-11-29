# The player app keeps nothing by reflection: org.json is part of Android, and the data layer
# (player-client) and ZXing are called directly. Keep the line numbers for readable crash reports.
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile
