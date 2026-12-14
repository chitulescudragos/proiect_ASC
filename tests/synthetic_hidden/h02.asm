.equ SYS_WRITE, 4
.equ SYS_EXIT, 1
.equ STDOUT, 1

.section .rodata
mesaj:      .asciz "Rezultat șir UTF-8: ăâîșț ĂÂÎȘȚ\t\"ok\"\\!\n"
lungime = . - mesaj - 1
antet:      .ascii "[ASC-0x00] "
antet_len = . - antet

.data
vector:     .long 10, 20, 30, 40, 50, 60
.equ NR_ELEM, (. - vector) / 4

.bss
tampon:     .space NR_ELEM * 4

.text
.globl main
main:
    movl $SYS_WRITE, %eax
    movl $STDOUT, %ebx
    movl $antet, %ecx
    movl $antet_len, %edx
    int $0x80

    movl $SYS_WRITE, %eax
    movl $STDOUT, %ebx
    movl $mesaj, %ecx
    movl $lungime, %edx
    int $0x80

    movl $NR_ELEM, %ecx
    xorl %esi, %esi
copiaza:
    movl vector(,%esi,4), %eax
    movl %eax, tampon(,%esi,4)
    incl %esi
    loop copiaza

    movl $SYS_EXIT, %eax
    xorl %ebx, %ebx
    int $0x80
