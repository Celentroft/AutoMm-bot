"""
Buttons and menus whose custom_id holds everything they need: they keep working after a restart.
Registered once in main.py with bot.add_dynamic_items(*PERSISTENT_ITEMS).
"""
from views.dealView.cancelButton import cancelButton
from views.dealView.closeButton import closeButton
from views.dealView.coinSelects import coinSelect, networkSelect
from views.dealView.confirmRoles import confirmRoles
from views.dealView.copyButtons import copyAddress, copyAmount
from views.dealView.decisionButtons import disputeButton, payReceiver, paySender, refundButton, releaseButton
from views.dealView.startButton import startButton
from views.dealView.swapRoles import swapRoles
from views.dealView.vouchModal import vouchButton
from views.dealView.walletModal import walletButton

PERSISTENT_ITEMS = (
    startButton, coinSelect, networkSelect, confirmRoles, swapRoles, cancelButton, copyAddress, copyAmount,
    releaseButton, refundButton, disputeButton, payReceiver, paySender, walletButton, vouchButton, closeButton
)
