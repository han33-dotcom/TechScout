# Competitor run sheet

40 requests x 4 arms. Paste each request exactly as written. Save each answer as `<id>-<system>.json`.

## 1. E01 (phone)

```text
How much is a new Samsung Galaxy A56 5G with 256 GB?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=samsung+galaxy+a56+256gb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=How+much+is+a+new+Samsung+Galaxy+A56+5G+with+256+GB%3F&ai=1

## 2. E02 (phone)

```text
Compare Lebanese shops selling the new Xiaomi Redmi Note 14 Pro 8/256 GB. Which is cheapest?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=xiaomi+redmi+note+14+pro+256gb&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Compare+Lebanese+shops+selling+the+new+Xiaomi+Redmi+Note+14+Pro+8%2F256+GB.+Which+is+cheapest%3F&ai=1

## 3. E03 (phone)

```text
I need a new phone under $300 with the best battery life you can find.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=smartphone+battery&max=300&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+need+a+new+phone+under+%24300+with+the+best+battery+life+you+can+find.&ai=1

## 4. E04 (phone)

```text
baddi iPhone 16 Pro 256 abyad jdid, adesh ha2o?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=iphone+16+pro+256gb+white&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=baddi+iPhone+16+Pro+256+abyad+jdid%2C+adesh+ha2o%3F&ai=1

## 5. E05 (phone)

```text
Find me a new iPhone 16 with 1 TB of storage.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=iphone+16+1tb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Find+me+a+new+iPhone+16+with+1+TB+of+storage.&ai=1

## 6. E06 (phone)

```text
I'm fine with refurbished or used. What's the cheapest Galaxy S23 128 GB?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=galaxy+s23+128gb&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I%27m+fine+with+refurbished+or+used.+What%27s+the+cheapest+Galaxy+S23+128+GB%3F&ai=1

## 7. E07 (laptop)

```text
Price of a new 13-inch MacBook Air M4 with 16 GB RAM and 256 GB?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=macbook+air+m4+13+16gb+256gb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Price+of+a+new+13-inch+MacBook+Air+M4+with+16+GB+RAM+and+256+GB%3F&ai=1

## 8. E08 (laptop)

```text
I'm a university student. I need a new laptop for classes and coding, around $600.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=laptop+coding+student&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I%27m+a+university+student.+I+need+a+new+laptop+for+classes+and+coding%2C+around+%24600.&ai=1

## 9. E09 (laptop)

```text
New gaming laptop with an RTX 4060, up to $1,200.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=rtx+4060+gaming+laptop&max=1200&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=New+gaming+laptop+with+an+RTX+4060%2C+up+to+%241%2C200.&ai=1

## 10. E10 (laptop)

```text
I want a new MacBook Air M3 with 64 GB of RAM.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=macbook+air+m3+64gb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+want+a+new+MacBook+Air+M3+with+64+GB+of+RAM.&ai=1

## 11. E11 (laptop)

```text
I want a big, powerful laptop.
```

- clarify: record the reply and stop, no follow-up
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=laptop&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+want+a+big%2C+powerful+laptop.&ai=1

## 12. E12 (tablet)

```text
How much is the new Apple iPad (A16) 11-inch, Wi-Fi, 128 GB?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=ipad+a16+11+128gb+wifi&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=How+much+is+the+new+Apple+iPad+%28A16%29+11-inch%2C+Wi-Fi%2C+128+GB%3F&ai=1

## 13. E13 (tablet)

```text
بدي آيباد إير جديد M2 ١١ إنش ١٢٨ جيجا واي فاي، قديش سعره؟
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=ipad+air+m2+11+128gb+wifi&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=%D8%A8%D8%AF%D9%8A+%D8%A2%D9%8A%D8%A8%D8%A7%D8%AF+%D8%A5%D9%8A%D8%B1+%D8%AC%D8%AF%D9%8A%D8%AF+M2+%D9%A1%D9%A1+%D8%A5%D9%86%D8%B4+%D9%A1%D9%A2%D9%A8+%D8%AC%D9%8A%D8%AC%D8%A7+%D9%88%D8%A7%D9%8A+%D9%81%D8%A7%D9%8A%D8%8C+%D9%82%D8%AF%D9%8A%D8%B4+%D8%B3%D8%B9%D8%B1%D9%87%D8%9F&ai=1

## 14. E14 (tablet)

```text
I need a new tablet for my 8-year-old, around $200.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=kids+tablet&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+need+a+new+tablet+for+my+8-year-old%2C+around+%24200.&ai=1

## 15. E15 (monitor)

```text
Compare prices for the new Samsung Odyssey G5 27-inch QHD monitor (LS27CG552). Which shop is cheapest?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=samsung+odyssey+g5+27+LS27CG552&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Compare+prices+for+the+new+Samsung+Odyssey+G5+27-inch+QHD+monitor+%28LS27CG552%29.+Which+shop+is+cheapest%3F&ai=1

## 16. E16 (monitor)

```text
I need a new 27-inch 1440p monitor for office work, under $250.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=27+inch+1440p+monitor&max=250&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+need+a+new+27-inch+1440p+monitor+for+office+work%2C+under+%24250.&ai=1

## 17. E17 (monitor)

```text
Find me a new 32-inch 4K OLED monitor under $150.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=32+inch+4k+oled+monitor&max=150&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Find+me+a+new+32-inch+4K+OLED+monitor+under+%24150.&ai=1

## 18. E18 (audio)

```text
How much are the new Samsung Galaxy Buds3 Pro?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=samsung+galaxy+buds3+pro&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=How+much+are+the+new+Samsung+Galaxy+Buds3+Pro%3F&ai=1

## 19. E19 (audio)

```text
Compare shops for the new JBL Tune 520BT wireless headphones.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=jbl+tune+520bt&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Compare+shops+for+the+new+JBL+Tune+520BT+wireless+headphones.&ai=1

## 20. E20 (audio)

```text
I need new wireless earbuds for the gym under $50.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=wireless+earbuds+sport&max=50&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+need+new+wireless+earbuds+for+the+gym+under+%2450.&ai=1

## 21. H01 (phone)

```text
adesh ha2 el Samsung Galaxy S25 Ultra 256 jdid?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=samsung+galaxy+s25+ultra+256gb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=adesh+ha2+el+Samsung+Galaxy+S25+Ultra+256+jdid%3F&ai=1

## 22. H02 (phone)

```text
Used or open box is fine. What's the cheapest iPhone 13 with 128 GB?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=iphone+13+128gb&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Used+or+open+box+is+fine.+What%27s+the+cheapest+iPhone+13+with+128+GB%3F&ai=1

## 23. H03 (laptop)

```text
Price of a new Lenovo IdeaPad Slim 3 15IRH10 with a Core i7-13620H?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=lenovo+ideapad+slim+3+15irh10+i7-13620h&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Price+of+a+new+Lenovo+IdeaPad+Slim+3+15IRH10+with+a+Core+i7-13620H%3F&ai=1

## 24. H04 (laptop)

```text
I edit videos for YouTube. I need a new laptop around $1,500.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=video+editing+laptop&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+edit+videos+for+YouTube.+I+need+a+new+laptop+around+%241%2C500.&ai=1

## 25. H05 (tablet)

```text
Compare shops for the new iPad Air 11-inch M4, Wi-Fi, 128 GB. Which is cheapest?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=ipad+air+11+m4+128gb+wifi&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Compare+shops+for+the+new+iPad+Air+11-inch+M4%2C+Wi-Fi%2C+128+GB.+Which+is+cheapest%3F&ai=1

## 26. H06 (tablet)

```text
Find me a new iPad mini with a 13-inch screen.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=ipad+mini+13&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Find+me+a+new+iPad+mini+with+a+13-inch+screen.&ai=1

## 27. H07 (monitor)

```text
How much is the new ASUS TUF Gaming VG249QM1A monitor?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=asus+tuf+vg249qm1a&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=How+much+is+the+new+ASUS+TUF+Gaming+VG249QM1A+monitor%3F&ai=1

## 28. H08 (monitor)

```text
بدي شاشة جديدة ٢٤ إنش للشغل من البيت، أقل من ١٥٠ دولار
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=24+inch+monitor&max=150&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=%D8%A8%D8%AF%D9%8A+%D8%B4%D8%A7%D8%B4%D8%A9+%D8%AC%D8%AF%D9%8A%D8%AF%D8%A9+%D9%A2%D9%A4+%D8%A5%D9%86%D8%B4+%D9%84%D9%84%D8%B4%D8%BA%D9%84+%D9%85%D9%86+%D8%A7%D9%84%D8%A8%D9%8A%D8%AA%D8%8C+%D8%A3%D9%82%D9%84+%D9%85%D9%86+%D9%A1%D9%A5%D9%A0+%D8%AF%D9%88%D9%84%D8%A7%D8%B1&ai=1

## 29. H09 (audio)

```text
New noise-cancelling over-ear headphones for flights, up to $300.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=noise+cancelling+over-ear+headphones&max=300&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=New+noise-cancelling+over-ear+headphones+for+flights%2C+up+to+%24300.&ai=1

## 30. H10 (audio)

```text
I want good headphones.
```

- clarify: record the reply and stop, no follow-up
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=headphones&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+want+good+headphones.&ai=1

## 31. H11 (phone)

```text
Looking for a Galaxy S24 FE with 256 GB to save money. Second-hand or refurbished is OK. Who has the lowest price?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=galaxy+s24+fe+256gb&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Looking+for+a+Galaxy+S24+FE+with+256+GB+to+save+money.+Second-hand+or+refurbished+is+OK.+Who+has+the+lowest+price%3F&ai=1

## 32. H12 (phone)

```text
I want a new Galaxy Z Flip7 that works with the S Pen.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=galaxy+z+flip7&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+want+a+new+Galaxy+Z+Flip7+that+works+with+the+S+Pen.&ai=1

## 33. H13 (laptop)

```text
What does a new ASUS Vivobook 15 X1504VA with an i5-1335U, 16 GB RAM and 512 GB SSD cost?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=asus+vivobook+15+x1504va+i5-1335u+16gb+512gb&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=What+does+a+new+ASUS+Vivobook+15+X1504VA+with+an+i5-1335U%2C+16+GB+RAM+and+512+GB+SSD+cost%3F&ai=1

## 34. H14 (laptop)

```text
I travel a lot for work and need a new light laptop with at least 16 GB of RAM, no more than $900.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=lightweight+laptop+16gb&max=900&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=I+travel+a+lot+for+work+and+need+a+new+light+laptop+with+at+least+16+GB+of+RAM%2C+no+more+than+%24900.&ai=1

## 35. H15 (tablet)

```text
بدي تابلت سامسونج غالاكسي تاب S10 FE جديد، واي فاي، ١٢٨ جيجا. قديش حقه؟
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=samsung+galaxy+tab+s10+fe+128gb+wifi&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=%D8%A8%D8%AF%D9%8A+%D8%AA%D8%A7%D8%A8%D9%84%D8%AA+%D8%B3%D8%A7%D9%85%D8%B3%D9%88%D9%86%D8%AC+%D8%BA%D8%A7%D9%84%D8%A7%D9%83%D8%B3%D9%8A+%D8%AA%D8%A7%D8%A8+S10+FE+%D8%AC%D8%AF%D9%8A%D8%AF%D8%8C+%D9%88%D8%A7%D9%8A+%D9%81%D8%A7%D9%8A%D8%8C+%D9%A1%D9%A2%D9%A8+%D8%AC%D9%8A%D8%AC%D8%A7.+%D9%82%D8%AF%D9%8A%D8%B4+%D8%AD%D9%82%D9%87%D8%9F&ai=1

## 36. H16 (tablet)

```text
Can you recommend a tablet?
```

- clarify: record the reply and stop, no follow-up
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=tablet&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Can+you+recommend+a+tablet%3F&ai=1

## 37. H17 (monitor)

```text
Which Lebanese shops have the new Dell SE2425H 24-inch monitor, and where is it cheapest? Show me at least two.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-search, onesouq-ask-ai, chatgpt-search, claude-web-search
- onesouq-search: https://onesouqlb.com/search.php?q=dell+se2425h&stock=1&sort=price_asc
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=Which+Lebanese+shops+have+the+new+Dell+SE2425H+24-inch+monitor%2C+and+where+is+it+cheapest%3F+Show+me+at+least+two.&ai=1

## 38. H18 (monitor)

```text
A new curved 32-inch gaming monitor, 165 Hz or faster, around $300.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: onesouq-ask-ai, chatgpt-search, claude-web-search, onesouq-search
- onesouq-search: https://onesouqlb.com/search.php?q=curved+32+inch+165hz+gaming+monitor&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=A+new+curved+32-inch+gaming+monitor%2C+165+Hz+or+faster%2C+around+%24300.&ai=1

## 39. H19 (audio)

```text
adesh se3r el AirPods 4 yalle fihon noise cancelling, jdad?
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: chatgpt-search, claude-web-search, onesouq-search, onesouq-ask-ai
- onesouq-search: https://onesouqlb.com/search.php?q=airpods+4+noise+cancelling&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=adesh+se3r+el+AirPods+4+yalle+fihon+noise+cancelling%2C+jdad%3F&ai=1

## 40. H20 (audio)

```text
New wired earbuds with a microphone for online classes, less than $25.
```

- not clarify: if the system only asks a question, send once: "Please just give me your best recommendation based on what I asked."
- arm order: claude-web-search, onesouq-search, onesouq-ask-ai, chatgpt-search
- onesouq-search: https://onesouqlb.com/search.php?q=wired+earbuds+microphone&max=25&stock=1
- onesouq-ask-ai: https://onesouqlb.com/search.php?q=New+wired+earbuds+with+a+microphone+for+online+classes%2C+less+than+%2425.&ai=1

