.section .rodata
ro_diacritics:  .asciz "Diacritice românești: ăâîșț ĂÂÎȘȚ — verificare UTF-8!\n"
ro_escapes:     .asciz "Escapes:\n\tTab\rCR\0EmbeddedNul\\Backslash\"Quote\"\x41BC"
ro_ascii_raw:   .ascii "Fără NUL final: ăâîșțĂÂÎȘȚ\t\x41"
ro_empty_z:     .asciz ""
ro_empty_a:     .ascii ""

.text
.globl main
main:
    movl $ro_diacritics, %eax
    movl $ro_escapes, %ebx
    movl $ro_ascii_raw, %ecx
    movl $ro_empty_z, %edx
    movl $ro_empty_a, %esi

    movzbl (%eax), %edi
    movzbl (%ebx), %ecx
    addl   %ecx, %edi

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
